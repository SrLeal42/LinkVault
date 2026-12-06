import uuid
from dataclasses import dataclass

from sqlalchemy import and_, exists, func, select
from sqlalchemy.orm import Session, selectinload

from app.auth.models import User
from app.collections.models import Collection, CollectionVisibility
from app.collections.service import count_collection_links
from app.core.errors import NotFoundError
from app.links.models import Link, LinkTag
from app.links.service import (
    DecodedCursor,
    apply_link_sort_and_cursor,
    build_link_search_predicate,
    decode_link_cursor,
    encode_link_cursor,
)
from app.public.schemas import (
    PublicCollectionResponse,
    PublicLinkListQueryParams,
    PublicLinkListResponse,
    PublicLinkResponse,
    PublicTagResponse,
)
from app.tags.models import Tag

MAX_PUBLIC_SLUG_LENGTH: int = 64


@dataclass(frozen=True, slots=True)
class PublicCollectionContext:
    collection: Collection
    public_slug: str
    owner_name: str | None


def _to_public_link_response(link: Link) -> PublicLinkResponse:
    sorted_tags = sorted(link.tags, key=lambda t: (t.name.lower(), str(t.id)))
    return PublicLinkResponse(
        id=link.id,
        url=link.url,
        title=link.title,
        description=link.description,
        tags=[tag.name for tag in sorted_tags],
        created_at=link.created_at,
        updated_at=link.updated_at,
    )


def resolve_public_collection(
    db: Session,
    *,
    slug: str,
) -> PublicCollectionContext:
    cleaned_slug = slug.strip()
    if not cleaned_slug or len(cleaned_slug) > MAX_PUBLIC_SLUG_LENGTH:
        raise NotFoundError(detail="Coleção pública não encontrada.")

    row = db.execute(
        select(Collection, User.name)
        .join(User, Collection.user_id == User.id)
        .where(
            Collection.public_slug == cleaned_slug,
            Collection.visibility == CollectionVisibility.PUBLIC,
            User.is_demo.is_(False),
        )
    ).one_or_none()

    if row is None:
        raise NotFoundError(detail="Coleção pública não encontrada.")

    collection, raw_owner_name = row
    if collection.public_slug is None:
        raise NotFoundError(detail="Coleção pública não encontrada.")

    owner_name = raw_owner_name.strip() if raw_owner_name and raw_owner_name.strip() else None
    return PublicCollectionContext(
        collection=collection,
        public_slug=collection.public_slug,
        owner_name=owner_name,
    )


def list_public_collection_tags(
    db: Session,
    *,
    collection_id: uuid.UUID,
    user_id: uuid.UUID,
) -> list[PublicTagResponse]:
    stmt = (
        select(Tag.name, func.count(LinkTag.link_id))
        .join(
            LinkTag,
            and_(
                LinkTag.tag_id == Tag.id,
                LinkTag.user_id == Tag.user_id,
            ),
        )
        .join(
            Link,
            and_(
                Link.id == LinkTag.link_id,
                Link.user_id == LinkTag.user_id,
            ),
        )
        .where(
            Link.collection_id == collection_id,
            Link.user_id == user_id,
            Tag.user_id == user_id,
        )
        .group_by(Tag.id, Tag.name)
        .order_by(func.lower(Tag.name).asc(), Tag.id.asc())
    )
    rows = db.execute(stmt).all()
    return [PublicTagResponse(name=name, link_count=int(count or 0)) for name, count in rows]


def get_public_collection_details(
    db: Session,
    *,
    context: PublicCollectionContext,
) -> PublicCollectionResponse:
    collection = context.collection
    link_count = count_collection_links(
        db,
        collection_id=collection.id,
        user_id=collection.user_id,
    )
    tags = list_public_collection_tags(
        db,
        collection_id=collection.id,
        user_id=collection.user_id,
    )
    return PublicCollectionResponse(
        name=collection.name,
        description=collection.description,
        public_slug=context.public_slug,
        owner_name=context.owner_name,
        link_count=link_count,
        tags=tags,
        created_at=collection.created_at,
        updated_at=collection.updated_at,
    )


def list_public_collection_links(
    db: Session,
    *,
    context: PublicCollectionContext,
    params: PublicLinkListQueryParams | None = None,
) -> PublicLinkListResponse:
    query = params or PublicLinkListQueryParams()
    collection = context.collection

    decoded_cursor: DecodedCursor | None = None
    if query.cursor is not None:
        decoded_cursor = decode_link_cursor(
            cursor=query.cursor,
            expected_sort=query.sort,
        )

    stmt = (
        select(Link)
        .options(selectinload(Link.tags))
        .where(
            Link.collection_id == collection.id,
            Link.user_id == collection.user_id,
        )
    )

    if query.tag is not None:
        normalized_tag = query.tag.lower()
        stmt = stmt.where(
            exists(
                select(1)
                .select_from(LinkTag)
                .join(
                    Tag,
                    and_(
                        Tag.id == LinkTag.tag_id,
                        Tag.user_id == LinkTag.user_id,
                    ),
                )
                .where(
                    LinkTag.link_id == Link.id,
                    LinkTag.user_id == collection.user_id,
                    func.lower(Tag.name) == normalized_tag,
                )
            )
        )

    if query.q is not None:
        stmt = stmt.where(build_link_search_predicate(query.q))

    stmt = apply_link_sort_and_cursor(stmt, sort=query.sort, decoded_cursor=decoded_cursor)
    stmt = stmt.limit(query.limit + 1)

    rows = list(db.scalars(stmt).all())
    has_more = len(rows) > query.limit
    page_items = rows[: query.limit]
    next_cursor = encode_link_cursor(link=page_items[-1], sort=query.sort) if has_more else None

    return PublicLinkListResponse(
        items=[_to_public_link_response(link) for link in page_items],
        next_cursor=next_cursor,
    )
