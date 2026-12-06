import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from app.auth.models import User
from app.collections.models import Collection, CollectionVisibility
from app.core.db import get_db
from app.links.models import Link
from app.main import app
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import DEFAULT_TEST_ORIGIN


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app, headers={"Origin": DEFAULT_TEST_ORIGIN})
    finally:
        app.dependency_overrides.clear()


def _register_and_get_credentials(
    client: TestClient,
    email: str,
    *,
    name: str | None = None,
) -> tuple[str, str, uuid.UUID]:
    payload: dict[str, str | None] = {
        "email": email,
        "password": "valid_secure_password_123",
    }
    if name is not None:
        payload["name"] = name
    res = client.post("/api/auth/register", json=payload)
    assert res.status_code == 201
    cookie = res.cookies["linkvault_session"]
    data = res.json()
    return cookie, str(data["csrf_token"]), uuid.UUID(str(data["user"]["id"]))


def test_public_collection_details_allowlist_tag_scoping_and_owner_privacy(
    client: TestClient,
) -> None:
    cookie_a, csrf_a, _ = _register_and_get_credentials(
        client,
        "curator_secret_email@linkvault.io",
        name="  Curador Editorial  ",
    )
    client.cookies.set("linkvault_session", cookie_a)

    pub_col_id = client.post(
        "/api/collections",
        json={"name": "Arquitetura Backend", "description": "Referências abertas."},
        headers={"X-CSRF-Token": csrf_a},
    ).json()["id"]
    priv_col_id = client.post(
        "/api/collections",
        json={"name": "Coleção Privada"},
        headers={"X-CSRF-Token": csrf_a},
    ).json()["id"]

    # Tag sem nenhum link associado
    client.post("/api/tags", json={"name": "OrfaSemLink"}, headers={"X-CSRF-Token": csrf_a})

    # Links na coleção pública (usam "Publica" e "Compartilhada")
    client.post(
        "/api/links",
        json={
            "url": "https://fastapi.tiangolo.com",
            "title": "FastAPI Docs",
            "description": "Framework REST em Python.",
            "notes": "Nota estritamente privada 1",
            "collection_id": pub_col_id,
            "tags": ["Publica", "Compartilhada"],
        },
        headers={"X-CSRF-Token": csrf_a},
    )

    # Links fora da coleção pública (usam "Compartilhada" e "PrivadaOnly")
    client.post(
        "/api/links",
        json={
            "url": "https://internal.example.com/1",
            "title": "Link Privado na Coleção",
            "collection_id": priv_col_id,
            "tags": ["Compartilhada", "PrivadaOnly"],
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    client.post(
        "/api/links",
        json={
            "url": "https://internal.example.com/2",
            "title": "Link Solto Privado",
            "tags": ["Compartilhada", "PrivadaOnly"],
        },
        headers={"X-CSRF-Token": csrf_a},
    )

    slug = str(
        client.post(
            f"/api/collections/{pub_col_id}/share",
            headers={"X-CSRF-Token": csrf_a},
        ).json()["public_slug"]
    )

    # Visitante anônimo (sem cookies)
    client.cookies.clear()
    res = client.get(f"/api/public/collections/{slug}")
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "public, max-age=60"

    body = res.json()
    assert set(body.keys()) == {
        "name",
        "description",
        "public_slug",
        "owner_name",
        "link_count",
        "tags",
        "created_at",
        "updated_at",
    }
    assert body["name"] == "Arquitetura Backend"
    assert body["description"] == "Referências abertas."
    assert body["public_slug"] == slug
    assert body["owner_name"] == "Curador Editorial"
    assert "curator_secret_email" not in res.text
    assert pub_col_id not in res.text
    assert body["link_count"] == 1
    assert body["tags"] == [
        {"name": "Compartilhada", "link_count": 1},
        {"name": "Publica", "link_count": 1},
    ]
    for tag_item in body["tags"]:
        assert set(tag_item.keys()) == {"name", "link_count"}

    # Proprietário sem nome cadastrado -> owner_name None (nunca vaza email) e coleção vazia
    cookie_b, csrf_b, _ = _register_and_get_credentials(client, "noname_secret@linkvault.io")
    client.cookies.set("linkvault_session", cookie_b)
    empty_col_id = client.post(
        "/api/collections",
        json={"name": "Coleção Vazia"},
        headers={"X-CSRF-Token": csrf_b},
    ).json()["id"]
    empty_slug = str(
        client.post(
            f"/api/collections/{empty_col_id}/share",
            headers={"X-CSRF-Token": csrf_b},
        ).json()["public_slug"]
    )

    client.cookies.clear()
    empty_res = client.get(f"/api/public/collections/{empty_slug}")
    assert empty_res.status_code == 200
    empty_body = empty_res.json()
    assert empty_body["owner_name"] is None
    assert "noname_secret" not in empty_res.text
    assert empty_body["link_count"] == 0
    assert empty_body["tags"] == []

    empty_links_res = client.get(f"/api/public/collections/{empty_slug}/links")
    assert empty_links_res.status_code == 200
    assert empty_links_res.json() == {"items": [], "next_cursor": None}


def test_public_links_privacy_isolation_notes_and_search(client: TestClient) -> None:
    cookie, csrf, _ = _register_and_get_credentials(client, "pub_notes@linkvault.io")
    client.cookies.set("linkvault_session", cookie)

    pub_col_id = client.post(
        "/api/collections",
        json={"name": "Pública"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]
    priv_col_id = client.post(
        "/api/collections",
        json={"name": "Privada"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]

    client.post(
        "/api/links",
        json={
            "url": "https://postgresql.org/docs/current/pgtrgm.html",
            "title": "PostgreSQL Trigram Indexing",
            "description": "Busca textual eficiente com índices GIN e 100% precisão.",
            "notes": "segredo_exclusivo_na_nota_privada",
            "collection_id": pub_col_id,
            "tags": ["Postgres", " indexing "],
        },
        headers={"X-CSRF-Token": csrf},
    )
    client.post(
        "/api/links",
        json={
            "url": "https://private.example.com",
            "title": "PostgreSQL Segredo Privado",
            "description": "Não pode aparecer no endpoint público.",
            "collection_id": priv_col_id,
            "tags": ["PrivadaOnly"],
        },
        headers={"X-CSRF-Token": csrf},
    )

    slug = str(
        client.post(
            f"/api/collections/{pub_col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )

    # Mesmo autenticado como o próprio dono, o endpoint público jamais retorna notes ou IDs internos
    owner_view = client.get(f"/api/public/collections/{slug}/links")
    assert owner_view.status_code == 200
    assert owner_view.headers.get("cache-control") == "public, max-age=60"
    items = owner_view.json()["items"]
    assert len(items) == 1
    assert set(items[0].keys()) == {
        "id",
        "url",
        "title",
        "description",
        "tags",
        "created_at",
        "updated_at",
    }
    assert items[0]["tags"] == ["indexing", "Postgres"]
    assert "segredo_exclusivo_na_nota_privada" not in owner_view.text
    assert pub_col_id not in owner_view.text

    # Visitante anônimo: busca em notes NÃO encontra o link
    client.cookies.clear()
    notes_search = client.get(
        f"/api/public/collections/{slug}/links",
        params={"q": "segredo_exclusivo_na_nota_privada"},
    )
    assert notes_search.status_code == 200
    assert notes_search.json()["items"] == []

    # Busca com typo via pg_trgm (`%>`) e escape literal de `%`
    trgm_search = client.get(
        f"/api/public/collections/{slug}/links",
        params={"q": "PostgrSQL"},
    )
    assert len(trgm_search.json()["items"]) == 1

    pct_search = client.get(
        f"/api/public/collections/{slug}/links",
        params={"q": "100%"},
    )
    assert len(pct_search.json()["items"]) == 1

    # Filtro por tag case-insensitive e tag privada de outra coleção
    tag_match = client.get(
        f"/api/public/collections/{slug}/links",
        params={"tag": "POSTGRES"},
    )
    assert len(tag_match.json()["items"]) == 1

    private_tag_probe = client.get(
        f"/api/public/collections/{slug}/links",
        params={"tag": "PrivadaOnly"},
    )
    assert private_tag_probe.status_code == 200
    assert private_tag_probe.json()["items"] == []

    # Parâmetros proibidos retornam 422 sem Cache-Control público
    for forbidden_param in ("collection_id", "tag_id", "user_id"):
        bad_param_res = client.get(
            f"/api/public/collections/{slug}/links",
            params={forbidden_param: str(uuid.uuid7())},
        )
        assert bad_param_res.status_code == 422
        assert bad_param_res.headers.get("cache-control") != "public, max-age=60"


def test_public_links_all_sorts_cursor_pagination_and_cross_collection_cursor(
    client: TestClient,
    db_session: Session,
) -> None:
    cookie, csrf, user_id = _register_and_get_credentials(client, "pub_sort@linkvault.io")
    client.cookies.set("linkvault_session", cookie)

    col_a_id = uuid.UUID(
        str(
            client.post(
                "/api/collections",
                json={"name": "Coleção A"},
                headers={"X-CSRF-Token": csrf},
            ).json()["id"]
        )
    )
    col_b_id = uuid.UUID(
        str(
            client.post(
                "/api/collections",
                json={"name": "Coleção B"},
                headers={"X-CSRF-Token": csrf},
            ).json()["id"]
        )
    )

    base = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
    link_1 = Link(
        user_id=user_id,
        collection_id=col_a_id,
        url="https://example.com/1",
        title="charlie",
        created_at=base - timedelta(minutes=30),
        updated_at=base - timedelta(minutes=5),
    )
    link_2 = Link(
        user_id=user_id,
        collection_id=col_a_id,
        url="https://example.com/2",
        title="Alpha",
        created_at=base - timedelta(minutes=20),
        updated_at=base - timedelta(minutes=20),
    )
    link_3 = Link(
        user_id=user_id,
        collection_id=col_a_id,
        url="https://example.com/3",
        title="bravo",
        created_at=base - timedelta(minutes=10),
        updated_at=base - timedelta(minutes=15),
    )
    link_b = Link(
        user_id=user_id,
        collection_id=col_b_id,
        url="https://example.com/b",
        title="Somente B",
        created_at=base - timedelta(minutes=25),
        updated_at=base - timedelta(minutes=25),
    )
    db_session.add_all([link_1, link_2, link_3, link_b])
    db_session.commit()

    slug_a = str(
        client.post(
            f"/api/collections/{col_a_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )
    slug_b = str(
        client.post(
            f"/api/collections/{col_b_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )
    client.cookies.clear()

    expected_orders = {
        "created_desc": ["bravo", "Alpha", "charlie"],
        "created_asc": ["charlie", "Alpha", "bravo"],
        "title_asc": ["Alpha", "bravo", "charlie"],
        "title_desc": ["charlie", "bravo", "Alpha"],
        "updated_desc": ["charlie", "bravo", "Alpha"],
    }

    for sort_opt, expected_titles in expected_orders.items():
        collected: list[str] = []
        cursor: str | None = None
        while True:
            query_params: dict[str, str | int] = {"sort": sort_opt, "limit": 2}
            if cursor is not None:
                query_params["cursor"] = cursor
            page_res = client.get(f"/api/public/collections/{slug_a}/links", params=query_params)
            assert page_res.status_code == 200
            page_data = page_res.json()
            collected.extend(item["title"] for item in page_data["items"])
            cursor = page_data["next_cursor"]
            if cursor is None:
                break
        assert collected == expected_titles

    # Cursor incompatível com sort ou corrompido -> 400 sem Cache-Control público
    first_page_a = client.get(
        f"/api/public/collections/{slug_a}/links",
        params={"sort": "created_desc", "limit": 1},
    ).json()
    valid_cursor_a = str(first_page_a["next_cursor"])

    mismatch_res = client.get(
        f"/api/public/collections/{slug_a}/links",
        params={"sort": "title_asc", "cursor": valid_cursor_a},
    )
    assert mismatch_res.status_code == 400
    assert mismatch_res.json()["type"] == "urn:linkvault:error:bad_request"
    assert mismatch_res.headers.get("cache-control") != "public, max-age=60"

    corrupt_res = client.get(
        f"/api/public/collections/{slug_a}/links",
        params={"cursor": "cursor-invalido-!!!"},
    )
    assert corrupt_res.status_code == 400

    # Cursor de slug_a aplicado em slug_b nunca vaza itens de slug_a
    cross_cursor_res = client.get(
        f"/api/public/collections/{slug_b}/links",
        params={"sort": "created_desc", "cursor": valid_cursor_a},
    )
    assert cross_cursor_res.status_code == 200
    returned_titles_b = [item["title"] for item in cross_cursor_res.json()["items"]]
    assert all(title == "Somente B" for title in returned_titles_b)


def test_public_endpoints_revocation_invalid_slugs_demo_defense_and_read_only(
    client: TestClient,
    db_session: Session,
) -> None:
    cookie, csrf, _ = _register_and_get_credentials(client, "pub_revoke@linkvault.io")
    client.cookies.set("linkvault_session", cookie)

    col_id = client.post(
        "/api/collections",
        json={"name": "Temporariamente Pública"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]
    priv_id = client.post(
        "/api/collections",
        json={"name": "Sempre Privada"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]

    old_slug = str(
        client.post(
            f"/api/collections/{col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )

    # Métodos de escrita nas rotas públicas são rejeitados (405) sem alterar estado
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        write_col = client.request(
            method,
            f"/api/public/collections/{old_slug}",
            json={"name": "Invasão"},
        )
        assert write_col.status_code == 405
        assert write_col.headers["content-type"] == "application/problem+json"

        write_links = client.request(
            method,
            f"/api/public/collections/{old_slug}/links",
            json={"url": "https://evil.example", "title": "Invasão"},
        )
        assert write_links.status_code == 405

    # Revoga compartilhamento -> ambos os endpoints retornam 404 sem Cache-Control público
    client.delete(f"/api/collections/{col_id}/share", headers={"X-CSRF-Token": csrf})
    client.cookies.clear()

    revoked_col = client.get(f"/api/public/collections/{old_slug}")
    assert revoked_col.status_code == 404
    assert revoked_col.headers.get("cache-control") != "public, max-age=60"
    assert client.get(f"/api/public/collections/{old_slug}/links").status_code == 404

    # Re-compartilhar gera novo slug; antigo segue permanentemente 404
    client.cookies.set("linkvault_session", cookie)
    new_slug = str(
        client.post(
            f"/api/collections/{col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )
    client.cookies.clear()
    assert client.get(f"/api/public/collections/{old_slug}").status_code == 404
    assert client.get(f"/api/public/collections/{new_slug}").status_code == 200

    # UUID privado, slug em branco ou > 64 chars -> 404
    assert client.get(f"/api/public/collections/{priv_id}").status_code == 404
    assert client.get("/api/public/collections/%20%20%20").status_code == 404
    assert client.get(f"/api/public/collections/{'a' * 65}").status_code == 404

    # Defesa em profundidade no banco: coleção pública ligada a usuário demo nunca é servida
    demo_user = User(
        email="demo-forced@demo.linkvault.local",
        password_hash="argon2id$mock",
        is_demo=True,
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    db_session.add(demo_user)
    db_session.flush()
    forced_demo_col = Collection(
        user_id=demo_user.id,
        name="Demo Forçada",
        visibility=CollectionVisibility.PUBLIC,
        public_slug="DemoForcedSlug16",
    )
    db_session.add(forced_demo_col)
    db_session.commit()

    assert client.get("/api/public/collections/DemoForcedSlug16").status_code == 404
