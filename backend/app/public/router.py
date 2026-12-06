from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.auth.dependencies import DbSession
from app.public.dependencies import PublicCollection
from app.public.schemas import (
    PublicCollectionResponse,
    PublicLinkListQueryParams,
    PublicLinkListResponse,
)
from app.public.service import (
    get_public_collection_details,
    list_public_collection_links,
)

PUBLIC_CACHE_CONTROL: str = "public, max-age=60"

router = APIRouter(prefix="/public/collections", tags=["public"])


@router.get(
    "/{slug}",
    operation_id="get_public_collection",
    response_model=PublicCollectionResponse,
    status_code=status.HTTP_200_OK,
    summary="Consulta os metadados públicos e as tags usadas em uma coleção compartilhada",
)
def get_public_collection_endpoint(
    context: PublicCollection,
    session: DbSession,
    response: Response,
) -> PublicCollectionResponse:
    result = get_public_collection_details(session, context=context)
    response.headers["Cache-Control"] = PUBLIC_CACHE_CONTROL
    return result


@router.get(
    "/{slug}/links",
    operation_id="list_public_collection_links",
    response_model=PublicLinkListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lista os links públicos de uma coleção compartilhada com busca, filtro e cursor",
)
def list_public_collection_links_endpoint(
    params: Annotated[PublicLinkListQueryParams, Query()],
    context: PublicCollection,
    session: DbSession,
    response: Response,
) -> PublicLinkListResponse:
    result = list_public_collection_links(session, context=context, params=params)
    response.headers["Cache-Control"] = PUBLIC_CACHE_CONTROL
    return result
