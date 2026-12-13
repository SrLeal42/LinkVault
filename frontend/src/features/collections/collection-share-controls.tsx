import { useId } from 'react';
import type * as React from 'react';
import { CheckIcon, CopyIcon, GlobeIcon, LockIcon } from '@/components/icons/icons';
import { Button } from '@/components/ui/button';
import { buildPublicCollectionPath, type CollectionResponse } from './collections-api';
import styles from './collection-share-controls.module.css';

export type CollectionShareControlsVariant = 'card' | 'banner';

export interface CollectionShareControlsProps {
  collection: CollectionResponse;
  variant: CollectionShareControlsVariant;
  isDemo: boolean;
  isBusy?: boolean;
  isCopied?: boolean;
  onShare: (collection: CollectionResponse) => void;
  onUnshare: (collection: CollectionResponse) => void;
  onCopyLink: (collection: CollectionResponse) => void;
}

export function CollectionShareControls({
  collection,
  variant,
  isDemo,
  isBusy = false,
  isCopied = false,
  onShare,
  onUnshare,
  onCopyLink,
}: CollectionShareControlsProps): React.JSX.Element {
  const demoHintId = useId();
  const isCard = variant === 'card';
  const isPublic =
    collection.visibility === 'public' &&
    collection.public_slug !== null &&
    collection.public_slug.length > 0;

  if (isPublic && collection.public_slug) {
    const publicPath = buildPublicCollectionPath(collection.public_slug);

    return (
      <div className={isCard ? styles.cardPublicRow : styles.bannerPublicRow}>
        <div className={styles.publicCopyGroup}>
          {!isCard && (
            <span className={styles.bannerStatusLabel}>
              Link público somente leitura ativo (notas privadas ocultas):
            </span>
          )}
          <code className={styles.slugCode} title={publicPath}>
            {publicPath}
          </code>
        </div>

        <div className={styles.actionsGroup}>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            leftIcon={isCopied ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
            aria-label={isCard ? `Copiar link público de ${collection.name}` : undefined}
            disabled={isBusy}
            onClick={() => {
              onCopyLink(collection);
            }}
          >
            {isCopied ? 'Copiado' : 'Copiar link'}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            leftIcon={<LockIcon size={14} />}
            aria-label={isCard ? `Revogar compartilhamento de ${collection.name}` : undefined}
            disabled={isBusy}
            onClick={() => {
              onUnshare(collection);
            }}
          >
            {isCard ? 'Tornar privada' : 'Revogar compartilhamento'}
          </Button>
        </div>
      </div>
    );
  }

  const privateRowClass = isCard
    ? [styles.cardPrivateRow, isDemo ? styles.cardPrivateRowWithHint : '']
        .filter(Boolean)
        .join(' ')
    : styles.bannerPrivateRow;

  return (
    <div className={privateRowClass}>
      {!isCard && !isDemo && (
        <p className={styles.privateHint}>
          Visível apenas na sua conta. Compartilhe para gerar um endereço público somente leitura
          sem expor notas pessoais.
        </p>
      )}

      {isDemo && (
        <p id={demoHintId} className={styles.demoHint}>
          {isCard
            ? 'Compartilhamento indisponível em contas de demonstração.'
            : 'Compartilhamento público indisponível em contas de demonstração.'}
        </p>
      )}

      <div className={styles.actionsGroup}>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          leftIcon={<GlobeIcon size={14} />}
          aria-label={isCard ? `Compartilhar coleção ${collection.name}` : undefined}
          aria-describedby={isDemo ? demoHintId : undefined}
          disabled={isDemo || isBusy}
          onClick={() => {
            onShare(collection);
          }}
        >
          {isCard ? 'Compartilhar' : 'Tornar pública'}
        </Button>
      </div>
    </div>
  );
}
