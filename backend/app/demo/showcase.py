import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.collections.models import Collection, CollectionVisibility
from app.core.config import PUBLIC_SHOWCASE_SLUG_PATTERN, Settings, get_settings
from app.core.security import hash_password, normalize_email
from app.links.models import Link, LinkTag
from app.tags.models import Tag

SHOWCASE_SEED_LOCK_ID: int = 847_291_503_118_421

SeedStatus = Literal["created", "synced", "skipped"]


class ShowcaseSlugConflictError(RuntimeError):
    """Levantada quando PUBLIC_SHOWCASE_SLUG já pertence à coleção de outro usuário."""


@dataclass(frozen=True, slots=True)
class ShowcaseCollectionSpec:
    name: str
    description: str


@dataclass(frozen=True, slots=True)
class ShowcaseLinkSpec:
    url: str
    title: str
    description: str | None
    notes: str | None
    tag_names: tuple[str, ...]
    minutes_ago: int
    updated_minutes_ago: int | None = None


@dataclass(frozen=True, slots=True)
class ShowcaseSeedResult:
    status: SeedStatus
    public_slug: str
    owner_email: str
    public_links_count: int
    private_links_count: int


SHOWCASE_PUBLIC_COLLECTION = ShowcaseCollectionSpec(
    name="Arquitetura & Web Moderna",
    description=(
        "Curadoria aberta de referências técnicas sobre APIs REST, PostgreSQL, "
        "segurança web, React e tipagem estática."
    ),
)

SHOWCASE_PRIVATE_COLLECTION = ShowcaseCollectionSpec(
    name="Segurança & Auth · Privada",
    description=(
        "Anotações internas de arquitetura e revisão de segurança mantidas "
        "fora do compartilhamento público."
    ),
)

SHOWCASE_PUBLIC_LINKS: tuple[ShowcaseLinkSpec, ...] = (
    ShowcaseLinkSpec(
        url="https://fastapi.tiangolo.com/",
        title="Documentação FastAPI",
        description="Referência oficial para APIs REST modernas com validação OpenAPI em Python.",
        notes="Nota confidencial de curadoria: revisar injeção de dependências e lifespan.",
        tag_names=("backend", "python", "fastapi"),
        minutes_ago=90,
        updated_minutes_ago=5,
    ),
    ShowcaseLinkSpec(
        url="https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API",
        title="MDN Web Docs — HTTP & Fetch",
        description="Especificação prática de cabeçalhos, cache, cookies HttpOnly e Fetch API.",
        notes=None,
        tag_names=("frontend", "web"),
        minutes_ago=80,
    ),
    ShowcaseLinkSpec(
        url="https://cheatsheetseries.owasp.org/",
        title="OWASP Cheat Sheet Series",
        description="Boas práticas de proteção contra CSRF, SSRF e gerenciamento de sessão.",
        notes="Nota confidencial de curadoria: base do modelo de ameaças da aplicação.",
        tag_names=("seguranca", "arquitetura"),
        minutes_ago=70,
        updated_minutes_ago=2,
    ),
    ShowcaseLinkSpec(
        url="https://www.postgresql.org/docs/current/pgtrgm.html",
        title="PostgreSQL — Busca Textual com pg_trgm e Índices GIN",
        description="Documentação oficial de busca por similaridade de trigramas no PostgreSQL.",
        notes="Nota confidencial de curadoria: operador %> combinado com ILIKE.",
        tag_names=("backend", "postgresql"),
        minutes_ago=60,
    ),
    ShowcaseLinkSpec(
        url="https://docs.sqlalchemy.org/en/20/orm/mapping_styles.html",
        title="SQLAlchemy 2.0 — Mapeamento Declarativo Tipado",
        description="Modelagem relacional com Mapped[] compatível com verificação estática strict.",
        notes=None,
        tag_names=("backend", "python", "postgresql"),
        minutes_ago=50,
    ),
    ShowcaseLinkSpec(
        url="https://www.rfc-editor.org/rfc/rfc9457",
        title="RFC 9457 — Problem Details for HTTP APIs",
        description="Padrão IETF para respostas estruturadas de erro HTTP em APIs REST.",
        notes="Nota confidencial de curadoria: nunca vazar stack traces em produção.",
        tag_names=("arquitetura", "backend", "seguranca"),
        minutes_ago=40,
    ),
    ShowcaseLinkSpec(
        url="https://react.dev/learn",
        title="React — Guia Oficial de Arquitetura de Interface",
        description="Fundamentos de composição declarativa, sincronização de estado e efeitos.",
        notes=None,
        tag_names=("frontend", "react"),
        minutes_ago=30,
    ),
    ShowcaseLinkSpec(
        url="https://www.typescriptlang.org/tsconfig/#strict",
        title="TypeScript — Configuração Strict de Ponta a Ponta",
        description="Guia das flags de verificação estática rigorosa para contratos tipados.",
        notes=None,
        tag_names=("frontend", "typescript"),
        minutes_ago=20,
    ),
    ShowcaseLinkSpec(
        url="https://www.w3.org/WAI/WCAG22/quickref/",
        title="W3C — Referência Rápida de Acessibilidade WCAG 2.2",
        description="Critérios verificáveis de contraste, foco por teclado, semântica e ARIA.",
        notes=None,
        tag_names=("frontend", "web"),
        minutes_ago=10,
    ),
)

SHOWCASE_PRIVATE_LINKS: tuple[ShowcaseLinkSpec, ...] = (
    ShowcaseLinkSpec(
        url="https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html",
        title="Checklist Interno de Rotação de Sessões",
        description="Critérios internos de expiração por inatividade e revogação em massa.",
        notes="Anotação confidencial restrita à coleção privada de apoio.",
        tag_names=("interno", "seguranca"),
        minutes_ago=35,
    ),
    ShowcaseLinkSpec(
        url="https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html",
        title="Plano Interno anti-SSRF para Fase 7",
        description="Requisitos de validação DNS e bloqueio de redes privadas.",
        notes="Anotação confidencial sobre extração futura de metadados.",
        tag_names=("interno", "seguranca"),
        minutes_ago=25,
    ),
)


def _find_collection_by_slug(
    db: Session,
    slug: str,
) -> tuple[Collection, User] | None:
    row = db.execute(
        select(Collection, User)
        .join(User, Collection.user_id == User.id)
        .where(Collection.public_slug == slug)
    ).one_or_none()
    if row is None:
        return None
    return row[0], row[1]


def _count_collection_links(db: Session, *, user_id: uuid.UUID, collection_id: uuid.UUID) -> int:
    count = db.scalar(
        select(func.count(Link.id)).where(
            Link.user_id == user_id,
            Link.collection_id == collection_id,
        )
    )
    return int(count or 0)


def _build_skipped_result(
    db: Session,
    *,
    owner: User,
    owner_email: str,
    public_collection: Collection,
    target_slug: str,
) -> ShowcaseSeedResult:
    public_count = _count_collection_links(
        db,
        user_id=owner.id,
        collection_id=public_collection.id,
    )
    private_col = db.scalar(
        select(Collection).where(
            Collection.user_id == owner.id,
            Collection.name == SHOWCASE_PRIVATE_COLLECTION.name,
            Collection.id != public_collection.id,
        )
    )
    private_count = (
        _count_collection_links(db, user_id=owner.id, collection_id=private_col.id)
        if private_col is not None
        else 0
    )
    return ShowcaseSeedResult(
        status="skipped",
        public_slug=target_slug,
        owner_email=owner_email,
        public_links_count=public_count,
        private_links_count=private_count,
    )


def _ensure_catalog_tags(
    db: Session,
    *,
    user_id: uuid.UUID,
    base_now: datetime,
) -> dict[str, Tag]:
    all_specs = (*SHOWCASE_PUBLIC_LINKS, *SHOWCASE_PRIVATE_LINKS)
    desired_names: dict[str, str] = {}
    for spec in all_specs:
        for tag_name in spec.tag_names:
            lowered = tag_name.lower()
            if lowered not in desired_names:
                desired_names[lowered] = tag_name

    existing_tags = list(db.scalars(select(Tag).where(Tag.user_id == user_id)).all())
    tags_by_lower: dict[str, Tag] = {tag.name.lower(): tag for tag in existing_tags}

    new_tags: list[Tag] = []
    for index, (lowered, canonical_name) in enumerate(desired_names.items()):
        if lowered not in tags_by_lower:
            tag = Tag(
                id=uuid.uuid7(),
                user_id=user_id,
                name=canonical_name,
                created_at=base_now - timedelta(minutes=100 - index),
            )
            tags_by_lower[lowered] = tag
            new_tags.append(tag)

    if new_tags:
        db.add_all(new_tags)
        db.flush()

    return tags_by_lower


def _insert_collection_links_batch(
    db: Session,
    *,
    user_id: uuid.UUID,
    collection_id: uuid.UUID,
    specs: tuple[ShowcaseLinkSpec, ...],
    tags_by_lower_name: dict[str, Tag],
    base_now: datetime,
) -> int:
    links: list[Link] = []
    link_tags: list[LinkTag] = []

    for spec in specs:
        created_at = base_now - timedelta(minutes=spec.minutes_ago)
        updated_at = (
            base_now - timedelta(minutes=spec.updated_minutes_ago)
            if spec.updated_minutes_ago is not None
            else created_at
        )
        link = Link(
            id=uuid.uuid7(),
            user_id=user_id,
            collection_id=collection_id,
            url=spec.url,
            title=spec.title,
            description=spec.description,
            notes=spec.notes,
            created_at=created_at,
            updated_at=updated_at,
        )
        links.append(link)
        for tag_name in spec.tag_names:
            tag = tags_by_lower_name[tag_name.lower()]
            link_tags.append(
                LinkTag(
                    link_id=link.id,
                    tag_id=tag.id,
                    user_id=user_id,
                )
            )

    if links:
        db.add_all(links)
        db.flush()
    if link_tags:
        db.add_all(link_tags)
        db.flush()

    return len(links)


def _sync_collection_links(
    db: Session,
    *,
    user_id: uuid.UUID,
    collection_id: uuid.UUID,
    specs: tuple[ShowcaseLinkSpec, ...],
    tags_by_lower_name: dict[str, Tag],
    base_now: datetime,
) -> int:
    existing_links = list(
        db.scalars(
            select(Link).where(
                Link.user_id == user_id,
                Link.collection_id == collection_id,
            )
        ).all()
    )
    existing_by_url = {link.url: link for link in existing_links}
    desired_urls = {spec.url for spec in specs}

    for old_link in existing_links:
        if old_link.url not in desired_urls:
            db.delete(old_link)
    db.flush()

    synced_pairs: list[tuple[Link, tuple[str, ...]]] = []
    for spec in specs:
        created_at = base_now - timedelta(minutes=spec.minutes_ago)
        updated_at = (
            base_now - timedelta(minutes=spec.updated_minutes_ago)
            if spec.updated_minutes_ago is not None
            else created_at
        )
        link = existing_by_url.get(spec.url)
        if link is None:
            link = Link(
                id=uuid.uuid7(),
                user_id=user_id,
                collection_id=collection_id,
                url=spec.url,
                title=spec.title,
                description=spec.description,
                notes=spec.notes,
                created_at=created_at,
                updated_at=updated_at,
            )
            db.add(link)
        else:
            link.title = spec.title
            link.description = spec.description
            link.notes = spec.notes
            link.updated_at = updated_at
        synced_pairs.append((link, spec.tag_names))

    db.flush()

    link_ids = [link.id for link, _ in synced_pairs]
    if link_ids:
        db.execute(
            delete(LinkTag).where(
                LinkTag.user_id == user_id,
                LinkTag.link_id.in_(link_ids),
            )
        )
        db.flush()

    new_link_tags = [
        LinkTag(
            link_id=link.id,
            tag_id=tags_by_lower_name[tag_name.lower()].id,
            user_id=user_id,
        )
        for link, tag_names in synced_pairs
        for tag_name in tag_names
    ]
    if new_link_tags:
        db.add_all(new_link_tags)
        db.flush()

    return len(synced_pairs)


def ensure_public_showcase_seed(
    db: Session,
    *,
    settings: Settings | None = None,
    sync: bool = False,
    now: datetime | None = None,
) -> ShowcaseSeedResult:
    cfg = settings or get_settings()
    base_now = now or datetime.now(UTC)
    target_slug = cfg.public_showcase_slug.strip()
    if not PUBLIC_SHOWCASE_SLUG_PATTERN.fullmatch(target_slug):
        raise ValueError(
            "PUBLIC_SHOWCASE_SLUG deve conter entre 1 e 64 caracteres URL-safe "
            "(letras, números, hífen ou underscore)."
        )

    normalized_email = normalize_email(cfg.public_showcase_owner_email)
    cleaned_owner_name = cfg.public_showcase_owner_name.strip()
    owner_name = cleaned_owner_name if cleaned_owner_name else None

    if not sync:
        existing = _find_collection_by_slug(db, target_slug)
        if existing is not None:
            col, owner = existing
            if normalize_email(owner.email) != normalized_email or owner.is_demo:
                raise ShowcaseSlugConflictError(
                    f"O slug público '{target_slug}' já está em uso por outra conta."
                )
            if col.visibility == CollectionVisibility.PUBLIC:
                return _build_skipped_result(
                    db,
                    owner=owner,
                    owner_email=normalized_email,
                    public_collection=col,
                    target_slug=target_slug,
                )

    db.execute(select(func.pg_advisory_xact_lock(SHOWCASE_SEED_LOCK_ID)))

    existing_after_lock = _find_collection_by_slug(db, target_slug)
    if existing_after_lock is not None:
        col, owner = existing_after_lock
        if normalize_email(owner.email) != normalized_email or owner.is_demo:
            raise ShowcaseSlugConflictError(
                f"O slug público '{target_slug}' já está em uso por outra conta."
            )
        if not sync and col.visibility == CollectionVisibility.PUBLIC:
            return _build_skipped_result(
                db,
                owner=owner,
                owner_email=normalized_email,
                public_collection=col,
                target_slug=target_slug,
            )

    curator = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if curator is None:
        ephemeral_secret = secrets.token_urlsafe(32)
        user_created_at = base_now - timedelta(hours=2)
        curator = User(
            id=uuid.uuid7(),
            email=normalized_email,
            password_hash=hash_password(ephemeral_secret, settings=cfg),
            name=owner_name,
            is_demo=False,
            expires_at=None,
            created_at=user_created_at,
            updated_at=user_created_at,
        )
        db.add(curator)
        db.flush()
    else:
        if curator.is_demo:
            raise ShowcaseSlugConflictError(
                "O e-mail configurado para o curador do showcase pertence a uma conta demo."
            )
        if sync and curator.name != owner_name:
            curator.name = owner_name
            curator.updated_at = base_now
            db.flush()

    public_col = db.scalar(
        select(Collection).where(
            Collection.user_id == curator.id,
            Collection.public_slug == target_slug,
        )
    )
    if public_col is None:
        public_col = db.scalar(
            select(Collection).where(
                Collection.user_id == curator.id,
                Collection.name == SHOWCASE_PUBLIC_COLLECTION.name,
            )
        )

    private_col = db.scalar(
        select(Collection).where(
            Collection.user_id == curator.id,
            Collection.name == SHOWCASE_PRIVATE_COLLECTION.name,
        )
    )
    if private_col is not None and public_col is not None and private_col.id == public_col.id:
        private_col = None

    if public_col is None:
        col_created_at = base_now - timedelta(minutes=110)
        public_col = Collection(
            id=uuid.uuid7(),
            user_id=curator.id,
            name=SHOWCASE_PUBLIC_COLLECTION.name,
            description=SHOWCASE_PUBLIC_COLLECTION.description,
            visibility=CollectionVisibility.PUBLIC,
            public_slug=target_slug,
            created_at=col_created_at,
            updated_at=col_created_at,
        )
        db.add(public_col)

        created_private = False
        if private_col is None:
            priv_created_at = base_now - timedelta(minutes=105)
            private_col = Collection(
                id=uuid.uuid7(),
                user_id=curator.id,
                name=SHOWCASE_PRIVATE_COLLECTION.name,
                description=SHOWCASE_PRIVATE_COLLECTION.description,
                visibility=CollectionVisibility.PRIVATE,
                public_slug=None,
                created_at=priv_created_at,
                updated_at=priv_created_at,
            )
            db.add(private_col)
            created_private = True

        db.flush()
        tags_by_lower = _ensure_catalog_tags(db, user_id=curator.id, base_now=base_now)

        public_count = _insert_collection_links_batch(
            db,
            user_id=curator.id,
            collection_id=public_col.id,
            specs=SHOWCASE_PUBLIC_LINKS,
            tags_by_lower_name=tags_by_lower,
            base_now=base_now,
        )
        if created_private:
            private_count = _insert_collection_links_batch(
                db,
                user_id=curator.id,
                collection_id=private_col.id,
                specs=SHOWCASE_PRIVATE_LINKS,
                tags_by_lower_name=tags_by_lower,
                base_now=base_now,
            )
        else:
            private_count = _count_collection_links(
                db,
                user_id=curator.id,
                collection_id=private_col.id,
            )

        return ShowcaseSeedResult(
            status="created",
            public_slug=target_slug,
            owner_email=normalized_email,
            public_links_count=public_count,
            private_links_count=private_count,
        )

    if not sync:
        public_col.visibility = CollectionVisibility.PUBLIC
        public_col.public_slug = target_slug
        public_col.updated_at = base_now
        db.flush()

        if private_col is None:
            priv_created_at = base_now - timedelta(minutes=105)
            private_col = Collection(
                id=uuid.uuid7(),
                user_id=curator.id,
                name=SHOWCASE_PRIVATE_COLLECTION.name,
                description=SHOWCASE_PRIVATE_COLLECTION.description,
                visibility=CollectionVisibility.PRIVATE,
                public_slug=None,
                created_at=priv_created_at,
                updated_at=priv_created_at,
            )
            db.add(private_col)
            db.flush()
            tags_by_lower = _ensure_catalog_tags(db, user_id=curator.id, base_now=base_now)
            private_count = _insert_collection_links_batch(
                db,
                user_id=curator.id,
                collection_id=private_col.id,
                specs=SHOWCASE_PRIVATE_LINKS,
                tags_by_lower_name=tags_by_lower,
                base_now=base_now,
            )
        else:
            private_count = _count_collection_links(
                db,
                user_id=curator.id,
                collection_id=private_col.id,
            )

        public_count = _count_collection_links(
            db,
            user_id=curator.id,
            collection_id=public_col.id,
        )
        return ShowcaseSeedResult(
            status="synced",
            public_slug=target_slug,
            owner_email=normalized_email,
            public_links_count=public_count,
            private_links_count=private_count,
        )

    public_col.name = SHOWCASE_PUBLIC_COLLECTION.name
    public_col.description = SHOWCASE_PUBLIC_COLLECTION.description
    public_col.visibility = CollectionVisibility.PUBLIC
    public_col.public_slug = target_slug
    public_col.updated_at = base_now

    if private_col is None:
        priv_created_at = base_now - timedelta(minutes=105)
        private_col = Collection(
            id=uuid.uuid7(),
            user_id=curator.id,
            name=SHOWCASE_PRIVATE_COLLECTION.name,
            description=SHOWCASE_PRIVATE_COLLECTION.description,
            visibility=CollectionVisibility.PRIVATE,
            public_slug=None,
            created_at=priv_created_at,
            updated_at=priv_created_at,
        )
        db.add(private_col)
    else:
        private_col.name = SHOWCASE_PRIVATE_COLLECTION.name
        private_col.description = SHOWCASE_PRIVATE_COLLECTION.description
        private_col.visibility = CollectionVisibility.PRIVATE
        private_col.public_slug = None
        private_col.updated_at = base_now

    db.flush()
    tags_by_lower = _ensure_catalog_tags(db, user_id=curator.id, base_now=base_now)

    public_count = _sync_collection_links(
        db,
        user_id=curator.id,
        collection_id=public_col.id,
        specs=SHOWCASE_PUBLIC_LINKS,
        tags_by_lower_name=tags_by_lower,
        base_now=base_now,
    )
    private_count = _sync_collection_links(
        db,
        user_id=curator.id,
        collection_id=private_col.id,
        specs=SHOWCASE_PRIVATE_LINKS,
        tags_by_lower_name=tags_by_lower,
        base_now=base_now,
    )

    return ShowcaseSeedResult(
        status="synced",
        public_slug=target_slug,
        owner_email=normalized_email,
        public_links_count=public_count,
        private_links_count=private_count,
    )
