import type * as React from 'react';
import { ExternalLinkIcon } from '@/components/icons/icons';
import {
  extractUrlHostname,
  formatEditorialDate,
  type LinkSortOption,
} from '@/features/links/links-api';
import { isSafeExternalUrl, type PublicLinkResponse } from './public-collection-api';
import styles from './public-link-card.module.css';

export interface PublicLinkCardProps {
  link: PublicLinkResponse;
  sort?: LinkSortOption;
  activeTag?: string;
  onSelectTag?: (tagName: string) => void;
}

export function PublicLinkCard({
  link,
  sort = 'created_desc',
  activeTag = '',
  onSelectTag,
}: PublicLinkCardProps): React.JSX.Element {
  const hostname = extractUrlHostname(link.url);
  const isUpdatedSort = sort === 'updated_desc';
  const relevantTimestamp = isUpdatedSort ? link.updated_at : link.created_at;
  const formattedDate = formatEditorialDate(relevantTimestamp);
  const datePrefix = isUpdatedSort ? 'ATUALIZADO ' : '';
  const isSafeUrl = isSafeExternalUrl(link.url);
  const normalizedActiveTag = activeTag.trim().toLowerCase();

  return (
    <article className={styles.card}>
      <div className={styles.metaRow}>
        <span className={styles.domain}>{hostname}</span>
        {formattedDate && (
          <>
            <span className={styles.metaSeparator} aria-hidden="true">
              ·
            </span>
            <time dateTime={relevantTimestamp} className={styles.date}>
              {datePrefix}
              {formattedDate}
            </time>
          </>
        )}
      </div>

      <h3 className={styles.title}>
        {isSafeUrl ? (
          <a
            href={link.url}
            target="_blank"
            rel="noopener noreferrer"
            className={styles.titleLink}
          >
            <span>{link.title}</span>
            <ExternalLinkIcon size={15} className={styles.externalIcon} />
          </a>
        ) : (
          <span className={styles.titleFallback}>{link.title}</span>
        )}
      </h3>

      {link.description && <p className={styles.description}>{link.description}</p>}

      {link.tags.length > 0 && (
        <div className={styles.tagsList}>
          {link.tags.map((tagName) => {
            const isTagActive =
              normalizedActiveTag.length > 0 &&
              normalizedActiveTag === tagName.trim().toLowerCase();

            if (!onSelectTag) {
              return (
                <span key={tagName} className={styles.tagStatic}>
                  #{tagName}
                </span>
              );
            }

            return (
              <button
                key={tagName}
                type="button"
                className={[styles.tagPill, isTagActive ? styles.tagPillActive : '']
                  .filter(Boolean)
                  .join(' ')}
                aria-pressed={isTagActive}
                onClick={() => {
                  onSelectTag(tagName);
                }}
              >
                #{tagName}
              </button>
            );
          })}
        </div>
      )}
    </article>
  );
}
