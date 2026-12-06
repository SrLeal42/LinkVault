from typing import Annotated

from fastapi import Depends

from app.auth.dependencies import DbSession
from app.public.service import PublicCollectionContext, resolve_public_collection


def get_public_collection(
    slug: str,
    session: DbSession,
) -> PublicCollectionContext:
    return resolve_public_collection(session, slug=slug)


PublicCollection = Annotated[PublicCollectionContext, Depends(get_public_collection)]
