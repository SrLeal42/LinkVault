import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.links.schemas import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    MAX_SEARCH_QUERY_LENGTH,
    LinkSortOption,
)


class PublicTagResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Nome da tag usada em links desta coleção pública.")
    link_count: int = Field(
        ge=1,
        description="Quantidade de links desta coleção pública associados à tag.",
    )


class PublicCollectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None
    public_slug: str
    owner_name: str | None = Field(
        default=None,
        description="Nome opcional de exibição do curador (nunca exibe e-mail).",
    )
    link_count: int = Field(ge=0, description="Quantidade total de links da coleção pública.")
    tags: list[PublicTagResponse] = Field(
        default_factory=list,
        description="Tags utilizadas exclusivamente nos links desta coleção pública.",
    )
    created_at: datetime
    updated_at: datetime


class PublicLinkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    url: str
    title: str
    description: str | None
    tags: list[str]
    created_at: datetime
    updated_at: datetime


class PublicLinkListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PublicLinkResponse]
    next_cursor: str | None = None


class PublicLinkListQueryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str | None = Field(
        default=None,
        max_length=MAX_SEARCH_QUERY_LENGTH,
        description="Termo de busca parcial ou por similaridade (pg_trgm) em título e descrição.",
    )
    tag: str | None = Field(
        default=None,
        max_length=60,
        description="Filtra links pelo nome da tag (case-insensitive).",
    )
    sort: LinkSortOption = Field(
        default=LinkSortOption.CREATED_DESC,
        description="Critério de ordenação determinística.",
    )
    limit: int = Field(
        default=DEFAULT_PAGE_LIMIT,
        ge=1,
        le=MAX_PAGE_LIMIT,
        description="Quantidade máxima de itens por página (1 a 100).",
    )
    cursor: str | None = Field(
        default=None,
        max_length=512,
        description="Cursor opaco (base64url) retornado na página anterior.",
    )

    @field_validator("q", "tag", "cursor", mode="before")
    @classmethod
    def _strip_optional_query_strings(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("O parâmetro de consulta deve ser um texto.")
        cleaned = v.strip()
        return cleaned if cleaned else None
