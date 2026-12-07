import argparse
import sys
from collections.abc import Sequence

from app.core.config import PUBLIC_SHOWCASE_SLUG_PATTERN, get_settings
from app.core.db import SessionLocal
from app.demo.showcase import (
    ShowcaseSeedResult,
    ShowcaseSlugConflictError,
    ensure_public_showcase_seed,
)


def run_seed(
    *,
    sync: bool = False,
    slug: str | None = None,
) -> ShowcaseSeedResult:
    settings = get_settings()
    if slug is not None:
        cleaned_slug = slug.strip()
        if not PUBLIC_SHOWCASE_SLUG_PATTERN.fullmatch(cleaned_slug):
            raise ValueError(
                "PUBLIC_SHOWCASE_SLUG deve conter entre 1 e 64 caracteres URL-safe "
                "(letras, números, hífen ou underscore)."
            )
        settings = settings.model_copy(update={"public_showcase_slug": cleaned_slug})

    with SessionLocal() as session:
        result = ensure_public_showcase_seed(session, settings=settings, sync=sync)
        session.commit()
        return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Popula de forma idempotente a coleção pública de exemplo do LinkVault."
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Sincroniza metadados, tags e links da coleção com o catálogo do código.",
    )
    parser.add_argument(
        "--slug",
        type=str,
        default=None,
        help="Sobrescreve PUBLIC_SHOWCASE_SLUG nesta execução.",
    )
    args = parser.parse_args(argv)

    try:
        result = run_seed(sync=bool(args.sync), slug=args.slug)
    except (ShowcaseSlugConflictError, ValueError) as exc:
        sys.stderr.write(f"Erro ao executar seed da coleção pública: {exc}\n")
        return 1

    sys.stdout.write(
        f"Seed público concluído: status={result.status} "
        f"slug={result.public_slug} rota=/c/{result.public_slug} "
        f"links_publicos={result.public_links_count} "
        f"links_privados={result.private_links_count}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
