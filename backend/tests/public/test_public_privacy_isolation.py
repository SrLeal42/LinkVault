import logging
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.auth.models import User
from app.collections.models import Collection, CollectionVisibility
from app.core.db import get_db
from app.core.logging import JsonLogFormatter
from app.main import app
from app.public.schemas import (
    PublicCollectionResponse,
    PublicLinkListResponse,
    PublicLinkResponse,
    PublicTagResponse,
)
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from tests.conftest import DEFAULT_TEST_ORIGIN

FORBIDDEN_PUBLIC_FIELDS: frozenset[str] = frozenset(
    {
        "notes",
        "email",
        "password",
        "password_hash",
        "user_id",
        "collection_id",
        "csrf_token",
        "token_hash",
        "is_demo",
        "expires_at",
        "visibility",
    }
)


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app, headers={"Origin": DEFAULT_TEST_ORIGIN})
    finally:
        app.dependency_overrides.clear()


def _register_user(
    client: TestClient,
    *,
    prefix: str,
    name: str | None = None,
) -> tuple[str, str, uuid.UUID, str]:
    suffix = uuid.uuid4().hex[:8]
    email = f"{prefix}-{suffix}@linkvault.io"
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
    return cookie, str(data["csrf_token"]), uuid.UUID(str(data["user"]["id"])), email


def _collect_schema_properties(
    schema_obj: dict[str, Any],
    components_schemas: dict[str, Any],
    visited: set[str] | None = None,
) -> set[str]:
    seen = visited if visited is not None else set()
    fields: set[str] = set()

    ref = schema_obj.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
        name = ref.removeprefix("#/components/schemas/")
        if name not in seen and name in components_schemas:
            seen.add(name)
            fields.update(
                _collect_schema_properties(components_schemas[name], components_schemas, seen)
            )
        return fields

    props = schema_obj.get("properties")
    if isinstance(props, dict):
        for prop_name, prop_schema in props.items():
            fields.add(str(prop_name))
            if isinstance(prop_schema, dict):
                fields.update(_collect_schema_properties(prop_schema, components_schemas, seen))

    items = schema_obj.get("items")
    if isinstance(items, dict):
        fields.update(_collect_schema_properties(items, components_schemas, seen))

    for combinator in ("anyOf", "oneOf", "allOf"):
        variants = schema_obj.get(combinator)
        if isinstance(variants, list):
            for variant in variants:
                if isinstance(variant, dict):
                    fields.update(_collect_schema_properties(variant, components_schemas, seen))

    return fields


def _extract_openapi_schema_fields(
    schema_name: str,
    components_schemas: dict[str, Any],
) -> set[str]:
    target = components_schemas.get(schema_name)
    assert isinstance(target, dict)
    return _collect_schema_properties(target, components_schemas)


def _normalize_problem_signature(body: dict[str, Any]) -> tuple[int, str, str, str]:
    return (
        int(body["status"]),
        str(body["type"]),
        str(body["title"]),
        str(body["detail"]),
    )


def test_public_link_id_cannot_be_abused_across_private_endpoints_or_batch_assign(
    client: TestClient,
) -> None:
    cookie_a, csrf_a, _, _ = _register_user(client, prefix="owner-a", name="Curador A")
    client.cookies.set("linkvault_session", cookie_a)

    pub_col_id = client.post(
        "/api/collections",
        json={"name": "Coleção Pública A"},
        headers={"X-CSRF-Token": csrf_a},
    ).json()["id"]

    secret_note = "segredo_abuso_uuid_estrito"
    client.post(
        "/api/links",
        json={
            "url": "https://developer.mozilla.org/en-US/docs/Web/HTTP",
            "title": "MDN HTTP Reference",
            "description": "Referência pública.",
            "notes": secret_note,
            "collection_id": pub_col_id,
            "tags": ["http"],
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    slug = str(
        client.post(
            f"/api/collections/{pub_col_id}/share",
            headers={"X-CSRF-Token": csrf_a},
        ).json()["public_slug"]
    )

    # 1. Visitante anônimo descobre o link_id pela API pública
    client.cookies.clear()
    pub_links_res = client.get(f"/api/public/collections/{slug}/links")
    assert pub_links_res.status_code == 200
    public_link_id = str(pub_links_res.json()["items"][0]["id"])
    assert secret_note not in pub_links_res.text

    # Visitante anônimo tenta acessar/modificar/excluir o recurso privado pelo link_id
    anon_get = client.get(f"/api/links/{public_link_id}")
    assert anon_get.status_code == 401
    assert secret_note not in anon_get.text

    anon_patch = client.patch(f"/api/links/{public_link_id}", json={"title": "Adulterado"})
    assert anon_patch.status_code in (401, 403)
    assert secret_note not in anon_patch.text

    anon_delete = client.delete(f"/api/links/{public_link_id}")
    assert anon_delete.status_code in (401, 403)

    # 2. Usuário B autenticado tenta acessar, editar, excluir ou sequestrar via link_ids
    cookie_b, csrf_b, _, _ = _register_user(client, prefix="attacker-b", name="Usuário B")
    client.cookies.set("linkvault_session", cookie_b)

    b_get = client.get(f"/api/links/{public_link_id}")
    assert b_get.status_code == 404
    assert secret_note not in b_get.text

    b_patch = client.patch(
        f"/api/links/{public_link_id}",
        json={"title": "Sequestrado por B"},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert b_patch.status_code == 404
    assert secret_note not in b_patch.text

    b_delete = client.delete(
        f"/api/links/{public_link_id}",
        headers={"X-CSRF-Token": csrf_b},
    )
    assert b_delete.status_code == 404

    b_create_hijack = client.post(
        "/api/collections",
        json={"name": "Sequestro em Lote", "link_ids": [public_link_id]},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert b_create_hijack.status_code == 404

    col_b_id = client.post(
        "/api/collections",
        json={"name": "Coleção Própria B"},
        headers={"X-CSRF-Token": csrf_b},
    ).json()["id"]
    b_patch_hijack = client.patch(
        f"/api/collections/{col_b_id}",
        json={"link_ids": [public_link_id]},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert b_patch_hijack.status_code == 404

    # 3. Conta Demo autenticada também recebe 404 ao tentar acessar/editar/excluir o link_id
    client.cookies.clear()
    demo_res = client.post("/api/auth/demo")
    assert demo_res.status_code == 201
    demo_cookie = demo_res.cookies["linkvault_session"]
    demo_csrf = str(demo_res.json()["csrf_token"])
    client.cookies.set("linkvault_session", demo_cookie)

    assert client.get(f"/api/links/{public_link_id}").status_code == 404
    assert (
        client.patch(
            f"/api/links/{public_link_id}",
            json={"title": "Demo Adulterado"},
            headers={"X-CSRF-Token": demo_csrf},
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/links/{public_link_id}",
            headers={"X-CSRF-Token": demo_csrf},
        ).status_code
        == 404
    )

    # 4. O recurso original de A e sua nota privada permanecem íntegros
    client.cookies.set("linkvault_session", cookie_a)
    owner_check = client.get(f"/api/links/{public_link_id}")
    assert owner_check.status_code == 200
    assert owner_check.json()["title"] == "MDN HTTP Reference"
    assert owner_check.json()["notes"] == secret_note
    assert owner_check.json()["collection_id"] == pub_col_id


def test_dynamic_privacy_transitions_move_note_update_and_collection_delete(
    client: TestClient,
) -> None:
    cookie, csrf, _, _ = _register_user(client, prefix="transitions")
    client.cookies.set("linkvault_session", cookie)

    pub_col_id = client.post(
        "/api/collections",
        json={"name": "Vitrine Dinâmica"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]
    priv_col_id = client.post(
        "/api/collections",
        json={"name": "Arquivo Privado"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]

    link_1_id = client.post(
        "/api/links",
        json={
            "url": "https://example.com/movido",
            "title": "Link que será movido",
            "collection_id": pub_col_id,
            "tags": ["exclusiva_movida", "comum"],
        },
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]
    link_2_id = client.post(
        "/api/links",
        json={
            "url": "https://example.com/mantido",
            "title": "Link que receberá nota privada",
            "collection_id": pub_col_id,
            "tags": ["mantida", "comum"],
        },
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]

    slug = str(
        client.post(
            f"/api/collections/{pub_col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )

    # 1. Adicionar nota privada em link JÁ público nunca vaza na listagem nem na busca pública
    added_note = "nota_adicionada_pos_compartilhamento_991"
    patch_note_res = client.patch(
        f"/api/links/{link_2_id}",
        json={"notes": added_note},
        headers={"X-CSRF-Token": csrf},
    )
    assert patch_note_res.status_code == 200
    assert client.get(f"/api/links/{link_2_id}").json()["notes"] == added_note

    client.cookies.clear()
    pub_after_note = client.get(f"/api/public/collections/{slug}/links")
    assert pub_after_note.status_code == 200
    assert added_note not in pub_after_note.text
    search_after_note = client.get(
        f"/api/public/collections/{slug}/links",
        params={"q": added_note},
    )
    assert search_after_note.json()["items"] == []

    # 2. Mover link_1 para coleção privada remove imediatamente link, contagem e tag exclusiva
    client.cookies.set("linkvault_session", cookie)
    move_res = client.patch(
        f"/api/links/{link_1_id}",
        json={"collection_id": priv_col_id},
        headers={"X-CSRF-Token": csrf},
    )
    assert move_res.status_code == 200

    client.cookies.clear()
    col_after_move = client.get(f"/api/public/collections/{slug}").json()
    assert col_after_move["link_count"] == 1
    tag_names_after_move = {t["name"] for t in col_after_move["tags"]}
    assert "exclusiva_movida" not in tag_names_after_move
    assert tag_names_after_move == {"comum", "mantida"}

    links_after_move = client.get(f"/api/public/collections/{slug}/links").json()["items"]
    assert [item["id"] for item in links_after_move] == [link_2_id]

    # 3. Desassociar link_2 (collection_id = None) zera contagem, tags e itens públicos
    client.cookies.set("linkvault_session", cookie)
    unassign_res = client.patch(
        f"/api/links/{link_2_id}",
        json={"collection_id": None},
        headers={"X-CSRF-Token": csrf},
    )
    assert unassign_res.status_code == 200

    client.cookies.clear()
    col_after_unassign = client.get(f"/api/public/collections/{slug}").json()
    assert col_after_unassign["link_count"] == 0
    assert col_after_unassign["tags"] == []
    assert client.get(f"/api/public/collections/{slug}/links").json()["items"] == []

    # 4. Reassociar link_2 e excluir a coleção pública -> slug morre (404), link segue privado
    client.cookies.set("linkvault_session", cookie)
    client.patch(
        f"/api/links/{link_2_id}",
        json={"collection_id": pub_col_id},
        headers={"X-CSRF-Token": csrf},
    )
    del_col_res = client.delete(
        f"/api/collections/{pub_col_id}",
        headers={"X-CSRF-Token": csrf},
    )
    assert del_col_res.status_code == 204

    client.cookies.clear()
    deleted_col_public = client.get(f"/api/public/collections/{slug}")
    assert deleted_col_public.status_code == 404
    assert deleted_col_public.headers.get("cache-control") != "public, max-age=60"
    assert client.get(f"/api/public/collections/{slug}/links").status_code == 404
    assert client.get(f"/api/links/{link_2_id}").status_code == 401

    client.cookies.set("linkvault_session", cookie)
    preserved_private = client.get(f"/api/links/{link_2_id}")
    assert preserved_private.status_code == 200
    assert preserved_private.json()["collection_id"] is None
    assert preserved_private.json()["notes"] == added_note


def test_multi_user_homonymous_tags_and_links_never_bleed_into_public_api(
    client: TestClient,
) -> None:
    cookie_a, csrf_a, _, email_a = _register_user(client, prefix="homonym-a", name="Autor A")
    client.cookies.set("linkvault_session", cookie_a)

    col_a_id = client.post(
        "/api/collections",
        json={"name": "Python A"},
        headers={"X-CSRF-Token": csrf_a},
    ).json()["id"]
    client.post(
        "/api/links",
        json={
            "url": "https://docs.python.org/3/",
            "title": "Guia Python Comum",
            "description": "Referência pública de A.",
            "notes": "nota_privada_usuario_a",
            "collection_id": col_a_id,
            "tags": ["python"],
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    slug_a = str(
        client.post(
            f"/api/collections/{col_a_id}/share",
            headers={"X-CSRF-Token": csrf_a},
        ).json()["public_slug"]
    )

    cookie_b, csrf_b, _, email_b = _register_user(client, prefix="homonym-b", name="Autor B")
    client.cookies.set("linkvault_session", cookie_b)

    priv_b_id = client.post(
        "/api/collections",
        json={"name": "Python Privado B"},
        headers={"X-CSRF-Token": csrf_b},
    ).json()["id"]
    pub_b_id = client.post(
        "/api/collections",
        json={"name": "Python Público B"},
        headers={"X-CSRF-Token": csrf_b},
    ).json()["id"]

    for idx, target_col in enumerate((priv_b_id, priv_b_id, pub_b_id), start=1):
        client.post(
            "/api/links",
            json={
                "url": f"https://secret-b.example.com/python-{idx}",
                "title": f"Guia Python Comum SegredoB-{idx}",
                "description": "Conteúdo exclusivo da conta B.",
                "notes": f"nota_privada_usuario_b_{idx}",
                "collection_id": target_col,
                "tags": ["python", "exclusiva_b"],
            },
            headers={"X-CSRF-Token": csrf_b},
        )
    client.post(
        f"/api/collections/{pub_b_id}/share",
        headers={"X-CSRF-Token": csrf_b},
    )

    # Testa tanto autenticado como Usuário B quanto como visitante anônimo
    for use_b_session in (True, False):
        if use_b_session:
            client.cookies.set("linkvault_session", cookie_b)
        else:
            client.cookies.clear()

        col_res = client.get(f"/api/public/collections/{slug_a}")
        assert col_res.status_code == 200
        col_data = col_res.json()
        assert col_data["link_count"] == 1
        assert col_data["tags"] == [{"name": "python", "link_count": 1}]
        assert email_a not in col_res.text
        assert email_b not in col_res.text

        links_res = client.get(
            f"/api/public/collections/{slug_a}/links",
            params={"tag": "python", "q": "Python"},
        )
        assert links_res.status_code == 200
        items = links_res.json()["items"]
        assert len(items) == 1
        assert items[0]["url"] == "https://docs.python.org/3/"
        assert "SegredoB" not in links_res.text
        assert "secret-b.example.com" not in links_res.text
        assert "nota_privada_usuario_a" not in links_res.text
        assert "nota_privada_usuario_b" not in links_res.text


def test_openapi_public_contract_is_read_only_and_forbids_private_fields() -> None:
    schema = app.openapi()
    paths = schema.get("paths", {})
    components_schemas = schema.get("components", {}).get("schemas", {})

    public_paths = {p: ops for p, ops in paths.items() if str(p).startswith("/api/public/")}
    assert len(public_paths) >= 2

    for path_name, operations in public_paths.items():
        assert isinstance(operations, dict)
        http_methods = {m.lower() for m in operations}
        assert http_methods == {"get"}, (
            f"Rota pública {path_name} não pode expor métodos de escrita: {http_methods}"
        )

        get_op = operations["get"]
        resp_200_schema = get_op["responses"]["200"]["content"]["application/json"]["schema"]
        exposed_fields = _collect_schema_properties(resp_200_schema, components_schemas)
        leaked = exposed_fields & FORBIDDEN_PUBLIC_FIELDS
        assert not leaked, f"Rota pública {path_name} expõe campos proibidos: {leaked}"

    for schema_name in (
        "PublicCollectionResponse",
        "PublicLinkListResponse",
        "PublicLinkResponse",
        "PublicTagResponse",
    ):
        schema_fields = _extract_openapi_schema_fields(schema_name, components_schemas)
        assert not (schema_fields & FORBIDDEN_PUBLIC_FIELDS)


def test_public_pydantic_schemas_reject_extra_private_fields() -> None:
    now = datetime.now(UTC)

    with pytest.raises(ValidationError):
        PublicTagResponse.model_validate(
            {"name": "python", "link_count": 1, "user_id": str(uuid.uuid7())}
        )

    for forbidden_key, sample_val in (
        ("email", "curador@linkvault.io"),
        ("user_id", str(uuid.uuid7())),
        ("visibility", "public"),
        ("is_demo", False),
    ):
        with pytest.raises(ValidationError):
            PublicCollectionResponse.model_validate(
                {
                    "name": "Coleção",
                    "description": None,
                    "public_slug": "slug-valido-123",
                    "owner_name": "Curador",
                    "link_count": 0,
                    "tags": [],
                    "created_at": now,
                    "updated_at": now,
                    forbidden_key: sample_val,
                }
            )

    for forbidden_key, sample_val in (
        ("notes", "nota privada vazada"),
        ("user_id", str(uuid.uuid7())),
        ("collection_id", str(uuid.uuid7())),
    ):
        with pytest.raises(ValidationError):
            PublicLinkResponse.model_validate(
                {
                    "id": uuid.uuid7(),
                    "url": "https://example.com",
                    "title": "Exemplo",
                    "description": None,
                    "tags": [],
                    "created_at": now,
                    "updated_at": now,
                    forbidden_key: sample_val,
                }
            )

    with pytest.raises(ValidationError):
        PublicLinkListResponse.model_validate(
            {"items": [], "next_cursor": None, "user_id": str(uuid.uuid7())}
        )


def test_public_404_side_channel_indistinguishability_and_no_set_cookie(
    client: TestClient,
    db_session: Session,
) -> None:
    cookie, csrf, _, _ = _register_user(client, prefix="sidechannel")
    client.cookies.set("linkvault_session", cookie)

    priv_col_id = str(
        client.post(
            "/api/collections",
            json={"name": "Privada Permanente"},
            headers={"X-CSRF-Token": csrf},
        ).json()["id"]
    )
    revoked_col_id = str(
        client.post(
            "/api/collections",
            json={"name": "Será Revogada"},
            headers={"X-CSRF-Token": csrf},
        ).json()["id"]
    )
    revoked_slug = str(
        client.post(
            f"/api/collections/{revoked_col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )
    client.delete(f"/api/collections/{revoked_col_id}/share", headers={"X-CSRF-Token": csrf})

    active_col_id = str(
        client.post(
            "/api/collections",
            json={"name": "Ativa Sem Set-Cookie"},
            headers={"X-CSRF-Token": csrf},
        ).json()["id"]
    )
    active_slug = str(
        client.post(
            f"/api/collections/{active_col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )

    suffix = uuid.uuid4().hex[:8]
    demo_slug = f"DemoSideCh{suffix}"
    demo_user = User(
        email=f"demo-side-{suffix}@demo.linkvault.local",
        password_hash="argon2id$mock",
        is_demo=True,
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    db_session.add(demo_user)
    db_session.flush()
    db_session.add(
        Collection(
            user_id=demo_user.id,
            name="Demo Forçada Side-Channel",
            visibility=CollectionVisibility.PUBLIC,
            public_slug=demo_slug,
        )
    )
    db_session.flush()

    client.cookies.clear()

    ok_col_res = client.get(f"/api/public/collections/{active_slug}")
    ok_links_res = client.get(f"/api/public/collections/{active_slug}/links")
    assert ok_col_res.status_code == 200
    assert ok_links_res.status_code == 200
    assert "set-cookie" not in ok_col_res.headers
    assert "set-cookie" not in ok_links_res.headers

    unknown_slug = f"inexistente-{suffix}"
    for endpoint_suffix in ("", "/links"):
        not_found_res = client.get(f"/api/public/collections/{unknown_slug}{endpoint_suffix}")
        private_uuid_res = client.get(f"/api/public/collections/{priv_col_id}{endpoint_suffix}")
        revoked_res = client.get(f"/api/public/collections/{revoked_slug}{endpoint_suffix}")
        demo_forced_res = client.get(f"/api/public/collections/{demo_slug}{endpoint_suffix}")

        responses_404 = (not_found_res, private_uuid_res, revoked_res, demo_forced_res)
        signatures = [_normalize_problem_signature(res.json()) for res in responses_404]
        assert len(set(signatures)) == 1
        assert signatures[0][0] == 404

        for res in responses_404:
            assert "set-cookie" not in res.headers
            assert res.headers.get("cache-control") != "public, max-age=60"


def test_public_requests_and_errors_never_leak_private_data_in_structured_logs(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    cookie, csrf, _, owner_email = _register_user(
        client,
        prefix="email_sentinela_privado",
        name="Curador Logs",
    )
    client.cookies.set("linkvault_session", cookie)

    col_id = client.post(
        "/api/collections",
        json={"name": "Coleção Auditada em Logs"},
        headers={"X-CSRF-Token": csrf},
    ).json()["id"]

    secret_note = "nota_sentinela_privada_logs_8821"
    client.post(
        "/api/links",
        json={
            "url": "https://fastapi.tiangolo.com/",
            "title": "FastAPI Audit",
            "description": "Descrição pública auditada.",
            "notes": secret_note,
            "collection_id": col_id,
            "tags": ["audit"],
        },
        headers={"X-CSRF-Token": csrf},
    )
    slug = str(
        client.post(
            f"/api/collections/{col_id}/share",
            headers={"X-CSRF-Token": csrf},
        ).json()["public_slug"]
    )

    client.cookies.clear()
    caplog.clear()
    formatter = JsonLogFormatter()

    with caplog.at_level(logging.INFO):
        assert client.get(f"/api/public/collections/{slug}").status_code == 200
        assert client.get(f"/api/public/collections/{slug}/links").status_code == 200
        assert (
            client.get(
                f"/api/public/collections/{slug}/links",
                params={"cursor": "cursor-corrompido"},
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"/api/public/collections/{slug}/links",
                params={"user_id": str(uuid.uuid7())},
            ).status_code
            == 422
        )
        assert client.get("/api/public/collections/slug-nao-existe-logs").status_code == 404

    formatted_logs = [formatter.format(record) for record in caplog.records]
    assert any("http.request.completed" in entry for entry in formatted_logs)

    joined_logs = "\n".join(formatted_logs)
    assert owner_email not in joined_logs
    assert "email_sentinela_privado" not in joined_logs
    assert secret_note not in joined_logs
    assert cookie not in joined_logs
    assert csrf not in joined_logs
