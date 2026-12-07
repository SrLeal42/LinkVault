import { apiClient, type ApiComponents } from '@/api/client';
import { parseApiError } from '@/api/errors';
import type { CollectionLinksFilterState } from '@/features/collections/collections-api';
import {
  DEFAULT_LINK_SORT,
  DEFAULT_LINKS_PAGE_LIMIT,
  LinksRequestError,
  type LinkSortOption,
} from '@/features/links/links-api';

export type PublicCollectionResponse = ApiComponents['schemas']['PublicCollectionResponse'];
export type PublicLinkResponse = ApiComponents['schemas']['PublicLinkResponse'];
export type PublicLinkListResponse = ApiComponents['schemas']['PublicLinkListResponse'];
export type PublicTagResponse = ApiComponents['schemas']['PublicTagResponse'];

export const PUBLIC_COLLECTIONS_QUERY_KEY_PREFIX = ['public', 'collections'] as const;
export const PUBLIC_COLLECTION_MAX_RETRIES = 6;

export function buildPublicCollectionQueryKey(
  slug: string,
): readonly ['public', 'collections', string] {
  return [...PUBLIC_COLLECTIONS_QUERY_KEY_PREFIX, slug] as const;
}

export function buildPublicCollectionLinksQueryKey(
  slug: string,
  filters: CollectionLinksFilterState,
  limit: number = DEFAULT_LINKS_PAGE_LIMIT,
): readonly unknown[] {
  return [
    ...buildPublicCollectionQueryKey(slug),
    'links',
    {
      q: filters.q,
      tag: filters.tag,
      sort: filters.sort,
      limit,
    },
  ] as const;
}

export function shouldRetryPublicQuery(
  failureCount: number,
  error: unknown,
  maxRetries: number = PUBLIC_COLLECTION_MAX_RETRIES,
): boolean {
  if (failureCount >= maxRetries) {
    return false;
  }
  const kind = error instanceof LinksRequestError ? error.kind : parseApiError(error).kind;
  return kind === 'network' || kind === 'server';
}

export function isPublicCollectionUnavailableError(error: unknown): boolean {
  if (!error) {
    return false;
  }
  const kind = error instanceof LinksRequestError ? error.kind : parseApiError(error).kind;
  return kind === 'not_found' || kind === 'validation';
}

export function isSafeExternalUrl(rawUrl: string): boolean {
  try {
    const { protocol } = new URL(rawUrl);
    return protocol === 'http:' || protocol === 'https:';
  } catch {
    return false;
  }
}

export async function fetchPublicCollection(
  slug: string,
  signal?: AbortSignal,
): Promise<PublicCollectionResponse> {
  let result: { data?: PublicCollectionResponse; error?: unknown; response: Response };
  try {
    result = await apiClient.GET('/api/public/collections/{slug}', {
      params: { path: { slug } },
      signal,
    });
  } catch (caught) {
    throw new LinksRequestError(parseApiError(caught));
  }

  if (!result.response.ok || !result.data) {
    throw new LinksRequestError(parseApiError(result.error, result.response));
  }

  return result.data;
}

export interface FetchPublicCollectionLinksPageParams {
  slug: string;
  q?: string;
  tag?: string;
  sort?: LinkSortOption;
  limit?: number;
  cursor?: string | null;
  signal?: AbortSignal;
}

export async function fetchPublicCollectionLinksPage({
  slug,
  q,
  tag,
  sort = DEFAULT_LINK_SORT,
  limit = DEFAULT_LINKS_PAGE_LIMIT,
  cursor,
  signal,
}: FetchPublicCollectionLinksPageParams): Promise<PublicLinkListResponse> {
  const query: {
    q?: string;
    tag?: string;
    sort: LinkSortOption;
    limit: number;
    cursor?: string;
  } = {
    sort,
    limit,
  };

  const cleanedQ = q?.trim() ?? '';
  if (cleanedQ.length > 0) {
    query.q = cleanedQ;
  }
  const cleanedTag = tag?.trim() ?? '';
  if (cleanedTag.length > 0) {
    query.tag = cleanedTag;
  }
  const cleanedCursor = cursor?.trim() ?? '';
  if (cleanedCursor.length > 0) {
    query.cursor = cleanedCursor;
  }

  let result: { data?: PublicLinkListResponse; error?: unknown; response: Response };
  try {
    result = await apiClient.GET('/api/public/collections/{slug}/links', {
      params: { path: { slug }, query },
      signal,
    });
  } catch (caught) {
    throw new LinksRequestError(parseApiError(caught));
  }

  if (!result.response.ok || !result.data) {
    throw new LinksRequestError(parseApiError(result.error, result.response));
  }

  return result.data;
}
