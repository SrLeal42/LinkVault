import { useEffect, useMemo, useState } from 'react';
import type * as React from 'react';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router';
import { parseApiError } from '@/api/errors';
import {
  AlertCircleIcon,
  ArrowRightIcon,
  CloseIcon,
  GlobeIcon,
  SearchIcon,
  SpinnerIcon,
} from '@/components/icons/icons';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/emptystate';
import { FormField, Input, Select } from '@/components/ui/formfield';
import { ROUTES, useAuth } from '@/features/auth/auth-context';
import {
  buildCollectionSearchParams,
  formatCollectionLinkCount,
  hasActiveCollectionFilters,
  parseCollectionSearchParams,
  type CollectionLinksFilterState,
} from '@/features/collections/collections-api';
import {
  DEFAULT_LINKS_PAGE_LIMIT,
  LINK_SORT_OPTIONS,
  formatEditorialDate,
  isLinkSortOption,
} from '@/features/links/links-api';
import {
  PUBLIC_COLLECTION_MAX_RETRIES,
  buildPublicCollectionLinksQueryKey,
  buildPublicCollectionQueryKey,
  fetchPublicCollection,
  fetchPublicCollectionLinksPage,
  isPublicCollectionUnavailableError,
  shouldRetryPublicQuery,
} from '@/features/public/public-collection-api';
import { PublicLinkCard } from '@/features/public/public-link-card';
import { useDelayedFlag } from '@/lib/use-delayed-flag';
import { useDocumentMetadata } from '@/lib/use-document-metadata';
import styles from './public-collection-page.module.css';

export interface PublicCollectionPageProps {
  searchDebounceMs?: number;
  coldStartThresholdMs?: number;
  maxRetries?: number;
  retryDelayMs?: number;
}

function PublicTopbar(): React.JSX.Element {
  const { isAuthenticated, isLoading } = useAuth();
  const showAuthenticatedCta = !isLoading && isAuthenticated;

  return (
    <header className={styles.topbar}>
      <div className={styles.topbarInner}>
        <Link to={ROUTES.HOME} className={styles.brandLink}>
          <span className={styles.brandStamp} aria-hidden="true">
            LV
          </span>
          <span className={styles.brandTextGroup}>
            <span className={styles.brandTitle}>LinkVault</span>
            <span className={styles.brandTag}>ARQUIVO DIGITAL</span>
          </span>
        </Link>

        <nav className={styles.topbarNav} aria-label="Navegação principal">
          {showAuthenticatedCta ? (
            <Link to={ROUTES.LIBRARY} className={styles.topbarCta}>
              <span>Acessar minha biblioteca</span>
              <ArrowRightIcon size={15} />
            </Link>
          ) : (
            <Link to={ROUTES.HOME} className={styles.topbarCta}>
              <span>Conhecer o LinkVault</span>
              <ArrowRightIcon size={15} />
            </Link>
          )}
        </nav>
      </div>
    </header>
  );
}

function PublicCollectionUnavailable(): React.JSX.Element {
  return (
    <EmptyState
      eyebrow="COLEÇÃO INDISPONÍVEL"
      title="Esta coleção não está disponível."
      description="O compartilhamento pode ter sido revogado, a coleção pode ter se tornado privada ou o endereço está incorreto."
      action={
        <Link to={ROUTES.HOME} className={styles.unavailableActionLink}>
          <span>Conhecer o LinkVault</span>
          <ArrowRightIcon size={15} />
        </Link>
      }
    />
  );
}

function PublicCollectionView({
  slug,
  searchDebounceMs = 300,
  coldStartThresholdMs = 3000,
  maxRetries = PUBLIC_COLLECTION_MAX_RETRIES,
  retryDelayMs,
}: PublicCollectionPageProps & { slug: string }): React.JSX.Element {
  const [searchParams, setSearchParams] = useSearchParams();
  const filters = useMemo(() => parseCollectionSearchParams(searchParams), [searchParams]);

  const [searchDraft, setSearchDraft] = useState<{
    baseUrlQuery: string;
    value: string;
  }>({
    baseUrlQuery: filters.q,
    value: filters.q,
  });

  const searchInputValue =
    searchDraft.baseUrlQuery === filters.q ? searchDraft.value : filters.q;

  useEffect(() => {
    const normalizedDraft = searchInputValue.trim();
    if (normalizedDraft === filters.q) {
      return;
    }

    const timerId = setTimeout(() => {
      setSearchParams(
        (prev) => buildCollectionSearchParams(prev, { q: normalizedDraft }),
        { replace: true },
      );
    }, searchDebounceMs);

    return () => {
      clearTimeout(timerId);
    };
  }, [filters.q, searchDebounceMs, searchInputValue, setSearchParams]);

  const retry = (count: number, error: unknown): boolean =>
    shouldRetryPublicQuery(count, error, maxRetries);
  const retryDelayOption = retryDelayMs === undefined ? {} : { retryDelay: retryDelayMs };

  const collectionQuery = useQuery({
    queryKey: buildPublicCollectionQueryKey(slug),
    queryFn: ({ signal }) => fetchPublicCollection(slug, signal),
    enabled: slug.length > 0,
    retry,
    ...retryDelayOption,
  });

  const linksQuery = useInfiniteQuery({
    queryKey: buildPublicCollectionLinksQueryKey(slug, filters, DEFAULT_LINKS_PAGE_LIMIT),
    initialPageParam: null as string | null,
    enabled: collectionQuery.isSuccess,
    retry,
    ...retryDelayOption,
    queryFn: ({ pageParam, signal }) =>
      fetchPublicCollectionLinksPage({
        slug,
        q: filters.q,
        tag: filters.tag,
        sort: filters.sort,
        limit: DEFAULT_LINKS_PAGE_LIMIT,
        cursor: pageParam,
        signal,
      }),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const isUnavailable =
    slug.length === 0 ||
    (collectionQuery.isError && isPublicCollectionUnavailableError(collectionQuery.error)) ||
    (linksQuery.isError && isPublicCollectionUnavailableError(linksQuery.error));

  const isColdStartSlow = useDelayedFlag(
    collectionQuery.isPending && slug.length > 0,
    coldStartThresholdMs,
  );

  const computedTitle = isUnavailable
    ? 'Coleção indisponível · LinkVault'
    : collectionQuery.data
      ? `${collectionQuery.data.name} · LinkVault`
      : 'Coleção pública · LinkVault';

  useDocumentMetadata({ title: computedTitle, robots: 'noindex' });

  const collection = collectionQuery.data ?? null;
  const tags = useMemo(() => collection?.tags ?? [], [collection?.tags]);

  const hasUnlistedActiveTag = useMemo(() => {
    if (filters.tag.length === 0) {
      return false;
    }
    const normalized = filters.tag.toLowerCase();
    return !tags.some((tag) => tag.name.toLowerCase() === normalized);
  }, [filters.tag, tags]);

  const allLinks = useMemo(
    () => linksQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [linksQuery.data],
  );

  const hasActiveFilters = hasActiveCollectionFilters(filters);

  const updateFilters = (patch: Partial<CollectionLinksFilterState>): void => {
    setSearchParams((prev) => buildCollectionSearchParams(prev, patch), { replace: true });
  };

  const handleSearchSubmit = (event: React.SubmitEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const normalized = searchInputValue.trim();
    setSearchDraft({ baseUrlQuery: normalized, value: normalized });
    updateFilters({ q: normalized });
  };

  const handleClearSearch = (): void => {
    setSearchDraft({ baseUrlQuery: '', value: '' });
    updateFilters({ q: '' });
  };

  const handleClearAllFilters = (): void => {
    setSearchDraft({ baseUrlQuery: '', value: '' });
    updateFilters({ q: '', tag: '' });
  };

  const handleToggleTag = (tagName: string): void => {
    const isSameTag = filters.tag.toLowerCase() === tagName.toLowerCase();
    updateFilters({ tag: isSameTag ? '' : tagName });
  };

  if (isUnavailable) {
    return (
      <main className={styles.main}>
        <PublicCollectionUnavailable />
      </main>
    );
  }

  if (collectionQuery.isPending) {
    return (
      <>
        {isColdStartSlow && (
          <div className={styles.coldStartBanner} role="status" aria-live="polite">
            <div className={styles.coldStartInner}>
              <SpinnerIcon size={16} className={styles.coldStartSpinner} />
              <span>
                Estamos iniciando o servidor de demonstração. Em hospedagem gratuita, a primeira
                conexão pode levar até um minuto — aguarde alguns instantes enquanto carregamos a
                coleção.
              </span>
            </div>
          </div>
        )}

        <main className={styles.main}>
          <div
            className={styles.skeletonSection}
            aria-busy="true"
            aria-label="Carregando coleção"
          >
            <p className={styles.skeletonStatusText}>Carregando coleção...</p>
            <div className={styles.skeletonCard} aria-hidden="true">
              <div className={styles.skeletonLineShort} />
              <div className={styles.skeletonLineTitle} />
              <div className={styles.skeletonLineBody} />
            </div>
          </div>
        </main>
      </>
    );
  }

  if (collectionQuery.isError || !collection) {
    const errorMessage = collectionQuery.isError
      ? parseApiError(collectionQuery.error).userMessage
      : 'Não foi possível carregar a coleção.';

    return (
      <main className={styles.main}>
        <div className={styles.errorBox} role="alert">
          <div className={styles.errorHeader}>
            <AlertCircleIcon size={16} className={styles.errorIcon} />
            <span>{errorMessage}</span>
          </div>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => {
              void collectionQuery.refetch();
            }}
          >
            Tentar novamente
          </Button>
        </div>
      </main>
    );
  }

  const formattedCount = formatCollectionLinkCount(collection.link_count);
  const formattedUpdated = formatEditorialDate(collection.updated_at);
  const ownerName = collection.owner_name?.trim() ?? '';
  const loadedCountLabel =
    allLinks.length === 1
      ? '001 REFERÊNCIA'
      : `${String(allLinks.length).padStart(3, '0')} REFERÊNCIAS`;

  return (
    <>
      <main className={styles.main}>
        <div className={styles.collectionHeader}>
          <p className={styles.eyebrow}>COLEÇÃO PÚBLICA</p>

          <div className={styles.metaGroup}>
            <span className={styles.visibilityBadgePublic}>
              <GlobeIcon size={13} />
              <span>Pública</span>
            </span>
            <span className={styles.metaSeparator} aria-hidden="true">
              ·
            </span>
            <span className={styles.linkCount}>{formattedCount}</span>
            {formattedUpdated && (
              <>
                <span className={styles.metaSeparator} aria-hidden="true">
                  ·
                </span>
                <time dateTime={collection.updated_at} className={styles.date}>
                  ATUALIZADA {formattedUpdated}
                </time>
              </>
            )}
            {ownerName.length > 0 && (
              <>
                <span className={styles.metaSeparator} aria-hidden="true">
                  ·
                </span>
                <span className={styles.curator}>CURADORIA DE {ownerName}</span>
              </>
            )}
          </div>

          <h1 className={styles.pageTitle}>{collection.name}</h1>
          {collection.description && (
            <p className={styles.pageSubtitle}>{collection.description}</p>
          )}
          <p className={styles.readOnlyNote}>Visualização somente leitura.</p>
        </div>

        <section
          className={styles.toolbar}
          aria-label="Pesquisa, filtro e ordenação da coleção pública"
        >
          <form role="search" className={styles.searchForm} onSubmit={handleSearchSubmit}>
            <div className={styles.searchInputWrapper}>
              <SearchIcon size={16} className={styles.searchIcon} />
              <Input
                id="public-collection-links-search"
                type="search"
                aria-label="Pesquisar links na coleção"
                placeholder="Pesquisar nesta coleção por título ou descrição..."
                className={styles.searchInput}
                value={searchInputValue}
                onChange={(event) => {
                  setSearchDraft({
                    baseUrlQuery: filters.q,
                    value: event.target.value,
                  });
                }}
              />
              {searchInputValue.length > 0 && (
                <button
                  type="button"
                  className={styles.clearSearchButton}
                  aria-label="Limpar pesquisa"
                  onClick={handleClearSearch}
                >
                  <CloseIcon size={14} />
                </button>
              )}
            </div>
            <Button type="submit" variant="secondary">
              Pesquisar
            </Button>
          </form>

          <div className={styles.filtersGrid}>
            <FormField id="public-collection-filter-tag" label="Tag">
              <Select
                value={filters.tag}
                onChange={(event) => {
                  updateFilters({ tag: event.target.value });
                }}
              >
                <option value="">Todas as tags</option>
                {hasUnlistedActiveTag && <option value={filters.tag}>#{filters.tag}</option>}
                {tags.map((tag) => (
                  <option key={tag.name} value={tag.name}>
                    {`#${tag.name} · ${String(tag.link_count)}`}
                  </option>
                ))}
              </Select>
            </FormField>

            <FormField id="public-collection-sort" label="Ordenar por">
              <Select
                value={filters.sort}
                onChange={(event) => {
                  const candidate = event.target.value;
                  if (isLinkSortOption(candidate)) {
                    updateFilters({ sort: candidate });
                  }
                }}
              >
                {LINK_SORT_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </FormField>
          </div>

          {hasActiveFilters && (
            <div className={styles.activeFiltersBar}>
              <span className={styles.activeFiltersSummary}>
                FILTROS ATIVOS
                {filters.q ? ` · BUSCA: "${filters.q}"` : ''}
                {filters.tag ? ` · TAG: #${filters.tag}` : ''}
              </span>
              <Button type="button" variant="ghost" size="sm" onClick={handleClearAllFilters}>
                Limpar filtros
              </Button>
            </div>
          )}
        </section>

        {linksQuery.isPending ? (
          <div
            className={styles.skeletonList}
            aria-busy="true"
            aria-label="Carregando referências da coleção"
          >
            <p className={styles.skeletonStatusText}>Carregando referências...</p>
            {[0, 1, 2].map((index) => (
              <div key={index} className={styles.skeletonCard} aria-hidden="true">
                <div className={styles.skeletonLineShort} />
                <div className={styles.skeletonLineTitle} />
                <div className={styles.skeletonLineBody} />
              </div>
            ))}
          </div>
        ) : linksQuery.isError ? (
          <div className={styles.errorBox} role="alert">
            <div className={styles.errorHeader}>
              <AlertCircleIcon size={16} className={styles.errorIcon} />
              <span>Não foi possível carregar os links.</span>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => {
                void linksQuery.refetch();
              }}
            >
              Tentar novamente
            </Button>
          </div>
        ) : allLinks.length === 0 ? (
          hasActiveFilters ? (
            <EmptyState
              eyebrow="PESQUISA E FILTROS"
              title="Nenhum link corresponde à pesquisa."
              description="Ajuste os termos buscados ou remova os filtros ativos para visualizar todos os links desta coleção."
              action={
                <Button type="button" variant="secondary" onClick={handleClearAllFilters}>
                  Limpar filtros
                </Button>
              }
            />
          ) : (
            <EmptyState
              eyebrow="COLEÇÃO VAZIA"
              title="Esta coleção ainda não possui links públicos."
              description="O curador ainda não adicionou referências a esta coleção compartilhada."
            />
          )
        ) : (
          <>
            <ul className={styles.linksList}>
              {allLinks.map((link) => (
                <li key={link.id}>
                  <PublicLinkCard
                    link={link}
                    sort={filters.sort}
                    activeTag={filters.tag}
                    onSelectTag={handleToggleTag}
                  />
                </li>
              ))}
            </ul>

            <div className={styles.listFooter}>
              <p className={styles.countReadout}>
                EXIBINDO {loadedCountLabel}
                {linksQuery.hasNextPage ? ' · MAIS ITENS DISPONÍVEIS' : ''}
              </p>

              {linksQuery.hasNextPage && (
                <Button
                  type="button"
                  variant="secondary"
                  isLoading={linksQuery.isFetchingNextPage}
                  loadingText="Carregando mais..."
                  onClick={() => {
                    void linksQuery.fetchNextPage();
                  }}
                >
                  Carregar mais referências
                </Button>
              )}
            </div>
          </>
        )}
      </main>

      <div className={styles.halftonePlinth} aria-hidden="true" />

      <footer className={styles.pageFooter}>
        <div className={styles.pageFooterInner}>
          <span>Coleção compartilhada pelo LinkVault.</span>
          <Link to={ROUTES.HOME} className={styles.footerLink}>
            Conhecer o LinkVault
          </Link>
        </div>
      </footer>
    </>
  );
}

export function PublicCollectionPage(props: PublicCollectionPageProps = {}): React.JSX.Element {
  const { slug = '' } = useParams<{ slug: string }>();
  const cleanedSlug = slug.trim();

  return (
    <div className={styles.page}>
      <PublicTopbar />
      <PublicCollectionView key={cleanedSlug} slug={cleanedSlug} {...props} />
    </div>
  );
}
