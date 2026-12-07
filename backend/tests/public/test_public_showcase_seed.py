import asyncio
import uuid
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from app.auth.models import User
from app.auth.service import cleanup_expired_demo_users
from app.collections.models import Collection, CollectionVisibility
from app.core.config import Settings
from app.core.db import get_db
from app.core.security import hash_password
from app.demo.showcase import (
    SHOWCASE_PRIVATE_COLLECTION,
    SHOWCASE_PRIVATE_LINKS,
    SHOWCASE_PUBLIC_COLLECTION,
    SHOWCASE_PUBLIC_LINKS,
    ShowcaseSlugConflictError,
    ensure_public_showcase_seed,
)
from app.links.models import Link
from app.main import app, lifespan
from fastapi.testclient import TestClient
from pydantic import ValidationError
from scripts import seed as seed_cli
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import DEFAULT_TEST_ORIGIN


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app, headers={"Origin": DEFAULT_TEST_ORIGIN})
    finally:
        app.dependency_overrides.clear()


def _make_showcase_settings(**overrides: object) -> Settings:
    suffix = uuid.uuid4().hex[:8]
    base: dict[str, object] = {
        "environment": "production",
        "seed_public_showcase": True,
        "public_showcase_slug": f"arquitetura-web-{suffix}",
        "public_showcase_owner_email": f"curadoria-{suffix}@linkvault.local",
        "public_showcase_owner_name": "LinkVault",
    }
    base.update(overrides)
    return Settings.model_validate(base)


def test_showcase_seed_initial_creation_and_zero_write_idempotency(
    db_session: Session,
) -> None:
    fixed_now = datetime(2026, 11, 20, 12, 0, 0, tzinfo=UTC)
    cfg = _make_showcase_settings()
    slug = cfg.public_showcase_slug
    email = cfg.public_showcase_owner_email

    first = ensure_public_showcase_seed(db_session, settings=cfg, now=fixed_now)
    assert first.status == "created"
    assert first.public_slug == slug
    assert first.owner_email == email
    assert first.public_links_count == len(SHOWCASE_PUBLIC_LINKS)
    assert first.private_links_count == len(SHOWCASE_PRIVATE_LINKS)

    curator = db_session.scalar(select(User).where(User.email == email))
    assert curator is not None
    assert curator.is_demo is False
    assert curator.expires_at is None
    assert curator.name == "LinkVault"
    assert curator.password_hash.startswith("$argon2id$")

    pub_col = db_session.scalar(select(Collection).where(Collection.public_slug == slug))
    assert pub_col is not None
    assert pub_col.user_id == curator.id
    assert pub_col.visibility == CollectionVisibility.PUBLIC
    assert pub_col.name == SHOWCASE_PUBLIC_COLLECTION.name

    priv_col = db_session.scalar(
        select(Collection).where(
            Collection.user_id == curator.id,
            Collection.name == SHOWCASE_PRIVATE_COLLECTION.name,
        )
    )
    assert priv_col is not None
    assert priv_col.visibility == CollectionVisibility.PRIVATE
    assert priv_col.public_slug is None

    initial_password_hash = curator.password_hash
    initial_pub_updated_at = pub_col.updated_at
    initial_link_ids = set(
        db_session.scalars(select(Link.id).where(Link.user_id == curator.id)).all()
    )
    assert len(initial_link_ids) == len(SHOWCASE_PUBLIC_LINKS) + len(SHOWCASE_PRIVATE_LINKS)

    later_now = datetime(2026, 11, 25, 18, 0, 0, tzinfo=UTC)
    second = ensure_public_showcase_seed(db_session, settings=cfg, now=later_now)
    assert second.status == "skipped"
    assert second.public_slug == slug
    assert second.public_links_count == len(SHOWCASE_PUBLIC_LINKS)
    assert second.private_links_count == len(SHOWCASE_PRIVATE_LINKS)

    db_session.refresh(curator)
    db_session.refresh(pub_col)
    assert curator.password_hash == initial_password_hash
    assert pub_col.updated_at == initial_pub_updated_at
    after_link_ids = set(
        db_session.scalars(select(Link.id).where(Link.user_id == curator.id)).all()
    )
    assert after_link_ids == initial_link_ids


def test_showcase_seed_public_api_privacy_isolation_search_sort_and_cursor(
    client: TestClient,
    db_session: Session,
) -> None:
    cfg = _make_showcase_settings()
    slug = cfg.public_showcase_slug
    ensure_public_showcase_seed(
        db_session,
        settings=cfg,
        now=datetime(2026, 11, 20, 12, 0, 0, tzinfo=UTC),
    )

    col_res = client.get(f"/api/public/collections/{slug}")
    assert col_res.status_code == 200
    col_body = col_res.json()
    assert col_body["name"] == SHOWCASE_PUBLIC_COLLECTION.name
    assert col_body["public_slug"] == slug
    assert col_body["owner_name"] == "LinkVault"
    assert col_body["link_count"] == len(SHOWCASE_PUBLIC_LINKS)
    assert "email" not in col_body
    assert "user_id" not in col_body

    tags_map = {item["name"]: item["link_count"] for item in col_body["tags"]}
    assert "interno" not in tags_map
    expected_public_seguranca = sum(
        1 for spec in SHOWCASE_PUBLIC_LINKS if "seguranca" in spec.tag_names
    )
    assert tags_map["seguranca"] == expected_public_seguranca

    links_res = client.get(f"/api/public/collections/{slug}/links")
    assert links_res.status_code == 200
    items = links_res.json()["items"]
    assert len(items) == len(SHOWCASE_PUBLIC_LINKS)
    private_urls = {spec.url for spec in SHOWCASE_PRIVATE_LINKS}
    for item in items:
        assert "notes" not in item
        assert "user_id" not in item
        assert "collection_id" not in item
        assert item["url"] not in private_urls
        assert "interno" not in item["tags"]

    # Palavra presente exclusivamente nas notas privadas nunca deve retornar resultados
    notes_leak_res = client.get(
        f"/api/public/collections/{slug}/links",
        params={"q": "confidencial"},
    )
    assert notes_leak_res.status_code == 200
    assert notes_leak_res.json()["items"] == []

    # Busca tolerante a erro via pg_trgm
    trgm_res = client.get(
        f"/api/public/collections/{slug}/links",
        params={"q": "fastap"},
    )
    assert trgm_res.status_code == 200
    assert any("FastAPI" in item["title"] for item in trgm_res.json()["items"])

    # Filtro por tag escopado à coleção pública
    tag_res = client.get(
        f"/api/public/collections/{slug}/links",
        params={"tag": "seguranca"},
    )
    assert tag_res.status_code == 200
    assert len(tag_res.json()["items"]) == expected_public_seguranca

    # Ordenações distintas (created_desc vs updated_desc vs title_asc)
    created_first = items[0]["title"]
    updated_res = client.get(
        f"/api/public/collections/{slug}/links",
        params={"sort": "updated_desc"},
    )
    assert updated_res.status_code == 200
    assert updated_res.json()["items"][0]["title"] == "OWASP Cheat Sheet Series"
    assert updated_res.json()["items"][0]["title"] != created_first

    title_asc_res = client.get(
        f"/api/public/collections/{slug}/links",
        params={"sort": "title_asc"},
    )
    assert title_asc_res.status_code == 200
    assert title_asc_res.json()["items"][0]["title"] == "Documentação FastAPI"

    # Paginação keyset completa (limit=4 sobre 9 links -> 4 + 4 + 1)
    collected_ids: list[str] = []
    cursor: str | None = None
    page_sizes: list[int] = []
    while True:
        params: dict[str, str | int] = {"limit": 4, "sort": "created_desc"}
        if cursor is not None:
            params["cursor"] = cursor
        page_res = client.get(f"/api/public/collections/{slug}/links", params=params)
        assert page_res.status_code == 200
        page_data = page_res.json()
        page_items = page_data["items"]
        page_sizes.append(len(page_items))
        collected_ids.extend(str(item["id"]) for item in page_items)
        cursor = page_data["next_cursor"]
        if cursor is None:
            break

    assert page_sizes == [4, 4, 1]
    assert len(collected_ids) == len(SHOWCASE_PUBLIC_LINKS)
    assert len(set(collected_ids)) == len(SHOWCASE_PUBLIC_LINKS)


def test_showcase_curator_account_cannot_login_and_survives_demo_cleanup(
    client: TestClient,
    db_session: Session,
) -> None:
    cfg = _make_showcase_settings()
    slug = cfg.public_showcase_slug
    email = cfg.public_showcase_owner_email
    now = datetime(2026, 11, 20, 12, 0, 0, tzinfo=UTC)
    ensure_public_showcase_seed(db_session, settings=cfg, now=now)

    for candidate_pwd in ("linkvault_curator_password_123", "arquitetura-web-123456"):
        login_res = client.post(
            "/api/auth/login",
            json={
                "email": email,
                "password": candidate_pwd,
            },
        )
        assert login_res.status_code == 401
        assert login_res.json()["detail"] == "E-mail ou senha inválidos."

    removed = cleanup_expired_demo_users(db_session, now=now)
    assert removed == 0
    assert client.get(f"/api/public/collections/{slug}").status_code == 200


def test_showcase_seed_sync_mode_restores_catalog_and_prunes_stale_links(
    db_session: Session,
) -> None:
    cfg = _make_showcase_settings()
    slug = cfg.public_showcase_slug
    email = cfg.public_showcase_owner_email
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=UTC)
    ensure_public_showcase_seed(db_session, settings=cfg, now=t0)

    curator = db_session.scalar(select(User).where(User.email == email))
    pub_col = db_session.scalar(select(Collection).where(Collection.public_slug == slug))
    assert curator is not None
    assert pub_col is not None
    original_user_id = curator.id
    original_col_id = pub_col.id

    # Adultera título de um link existente, descrição da coleção e insere link obsoleto
    fastapi_link = db_session.scalar(
        select(Link).where(
            Link.collection_id == pub_col.id,
            Link.url == "https://fastapi.tiangolo.com/",
        )
    )
    assert fastapi_link is not None
    fastapi_link.title = "Título Adulterado Manualmente"
    pub_col.description = "Descrição Antiga"

    stale_link = Link(
        id=uuid.uuid7(),
        user_id=curator.id,
        collection_id=pub_col.id,
        url="https://obsolete.example.com/removed",
        title="Link Obsoleto",
        description=None,
        notes=None,
        created_at=t0,
        updated_at=t0,
    )
    db_session.add(stale_link)
    db_session.flush()

    synced = ensure_public_showcase_seed(
        db_session,
        settings=cfg.model_copy(update={"public_showcase_owner_name": "Equipe LinkVault"}),
        sync=True,
        now=datetime(2026, 11, 21, 12, 0, 0, tzinfo=UTC),
    )
    assert synced.status == "synced"
    assert synced.public_links_count == len(SHOWCASE_PUBLIC_LINKS)
    assert synced.private_links_count == len(SHOWCASE_PRIVATE_LINKS)

    db_session.refresh(curator)
    db_session.refresh(pub_col)
    db_session.refresh(fastapi_link)
    assert curator.id == original_user_id
    assert curator.name == "Equipe LinkVault"
    assert pub_col.id == original_col_id
    assert pub_col.description == SHOWCASE_PUBLIC_COLLECTION.description
    assert fastapi_link.title == "Documentação FastAPI"
    assert (
        db_session.scalar(select(Link).where(Link.url == "https://obsolete.example.com/removed"))
        is None
    )


def test_showcase_slug_override_rotation_and_settings_validation(
    client: TestClient,
    db_session: Session,
) -> None:
    cfg_v1 = _make_showcase_settings()
    old_slug = cfg_v1.public_showcase_slug
    new_slug = f"acervo-oficial-{uuid.uuid4().hex[:8]}"

    ensure_public_showcase_seed(db_session, settings=cfg_v1)
    assert client.get(f"/api/public/collections/{old_slug}").status_code == 200

    # Rotaciona PUBLIC_SHOWCASE_SLUG sem duplicar a coleção do curador
    cfg_v2 = cfg_v1.model_copy(update={"public_showcase_slug": new_slug})
    rotated = ensure_public_showcase_seed(db_session, settings=cfg_v2)
    assert rotated.status == "synced"
    assert rotated.public_slug == new_slug

    assert client.get(f"/api/public/collections/{old_slug}").status_code == 404
    assert client.get(f"/api/public/collections/{new_slug}").status_code == 200

    for invalid_slug in ("", "   ", "slug com espaco", "barra/invalida", "a" * 65):
        with pytest.raises(ValidationError):
            _make_showcase_settings(public_showcase_slug=invalid_slug)


def test_showcase_seed_raises_on_slug_conflict_with_other_user(
    db_session: Session,
) -> None:
    cfg = _make_showcase_settings()
    conflict_slug = cfg.public_showcase_slug

    other_user = User(
        id=uuid.uuid7(),
        email=f"outro-{uuid.uuid4().hex[:8]}@linkvault.io",
        password_hash=hash_password("secure_user_password_123"),
        name="Outro Usuário",
        is_demo=False,
        expires_at=None,
    )
    db_session.add(other_user)
    db_session.flush()

    other_col = Collection(
        id=uuid.uuid7(),
        user_id=other_user.id,
        name="Minha Coleção Pessoal",
        description="Não pode ser sobrescrita pelo seed.",
        visibility=CollectionVisibility.PUBLIC,
        public_slug=conflict_slug,
    )
    db_session.add(other_col)
    db_session.flush()

    with pytest.raises(ShowcaseSlugConflictError):
        ensure_public_showcase_seed(db_session, settings=cfg)

    db_session.refresh(other_col)
    assert other_col.user_id == other_user.id
    assert other_col.name == "Minha Coleção Pessoal"


def test_lifespan_respects_environment_test_and_seed_flag(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_cfg = _make_showcase_settings(
        environment="test",
        seed_public_showcase=True,
        public_showcase_slug="slug-lifespan-test",
    )
    disabled_cfg = _make_showcase_settings(
        environment="production",
        seed_public_showcase=False,
        public_showcase_slug="slug-lifespan-prod",
    )
    prod_cfg = _make_showcase_settings(
        environment="production",
        seed_public_showcase=True,
        public_showcase_slug="slug-lifespan-prod",
    )

    assert test_cfg.should_seed_public_showcase_on_startup is False
    assert disabled_cfg.should_seed_public_showcase_on_startup is False
    assert prod_cfg.should_seed_public_showcase_on_startup is True

    @contextmanager
    def fake_session_local() -> Iterator[Session]:
        yield db_session

    monkeypatch.setattr("app.main.SessionLocal", fake_session_local)

    async def _run_lifespan_once() -> None:
        async with lifespan(app):
            pass

    monkeypatch.setattr("app.main.get_settings", lambda: test_cfg)
    asyncio.run(_run_lifespan_once())
    assert (
        db_session.scalar(select(Collection).where(Collection.public_slug == "slug-lifespan-test"))
        is None
    )

    monkeypatch.setattr("app.main.get_settings", lambda: prod_cfg)
    asyncio.run(_run_lifespan_once())
    assert (
        db_session.scalar(select(Collection).where(Collection.public_slug == "slug-lifespan-prod"))
        is not None
    )


def test_seed_cli_success_sync_and_conflict_exit_codes(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    @contextmanager
    def fake_session_local() -> Iterator[Session]:
        yield db_session

    cfg = _make_showcase_settings()
    monkeypatch.setattr("scripts.seed.SessionLocal", fake_session_local)
    monkeypatch.setattr("scripts.seed.get_settings", lambda: cfg)

    code_created = seed_cli.main(["--slug", "cli-showcase-slug"])
    assert code_created == 0
    out_created = capsys.readouterr()
    assert "status=created" in out_created.out
    assert "slug=cli-showcase-slug" in out_created.out

    code_skipped = seed_cli.main(["--slug", "cli-showcase-slug"])
    assert code_skipped == 0
    out_skipped = capsys.readouterr()
    assert "status=skipped" in out_skipped.out

    code_synced = seed_cli.main(["--slug", "cli-showcase-slug", "--sync"])
    assert code_synced == 0
    out_synced = capsys.readouterr()
    assert "status=synced" in out_synced.out

    code_invalid = seed_cli.main(["--slug", "slug invalido com espaco"])
    assert code_invalid == 1
    out_invalid = capsys.readouterr()
    assert "Erro ao executar seed" in out_invalid.err
