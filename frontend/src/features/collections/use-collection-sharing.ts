import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { parseApiError } from '@/api/errors';
import { useToast } from '@/components/ui/toast-context';
import { useAuth } from '@/features/auth/auth-context';
import { buildPublicCollectionQueryKey } from '@/features/public/public-collection-api';
import {
  COLLECTIONS_LIST_QUERY_KEY,
  COLLECTIONS_QUERY_KEY_PREFIX,
  buildCollectionDetailQueryKey,
  buildPublicCollectionUrl,
  shareCollection,
  unshareCollection,
  type CollectionResponse,
} from './collections-api';

export type CollectionShareIntent =
  | { mode: 'share'; collection: CollectionResponse }
  | { mode: 'unshare'; collection: CollectionResponse }
  | null;

export interface UseCollectionSharingResult {
  isDemo: boolean;
  pendingIntent: CollectionShareIntent;
  isMutating: boolean;
  copiedCollectionId: string | null;
  requestShare: (collection: CollectionResponse) => void;
  requestUnshare: (collection: CollectionResponse) => void;
  closeIntent: () => void;
  confirmIntent: () => Promise<void>;
  copyPublicLink: (collection: CollectionResponse) => Promise<void>;
}

export function useCollectionSharing(): UseCollectionSharingResult {
  const { isDemo } = useAuth();
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const [pendingIntent, setPendingIntent] = useState<CollectionShareIntent>(null);
  const [isMutating, setIsMutating] = useState(false);
  const [copiedCollectionId, setCopiedCollectionId] = useState<string | null>(null);
  const copyResetTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (copyResetTimerRef.current !== null) {
        clearTimeout(copyResetTimerRef.current);
      }
    };
  }, []);

  const syncCollectionInCache = useCallback(
    (updated: CollectionResponse): void => {
      queryClient.setQueryData<CollectionResponse>(
        buildCollectionDetailQueryKey(updated.id),
        updated,
      );
      queryClient.setQueryData<CollectionResponse[]>(COLLECTIONS_LIST_QUERY_KEY, (previous) =>
        previous
          ? previous.map((item) => (item.id === updated.id ? updated : item))
          : previous,
      );
      void queryClient.invalidateQueries({ queryKey: COLLECTIONS_QUERY_KEY_PREFIX });
    },
    [queryClient],
  );

  const requestShare = useCallback(
    (collection: CollectionResponse): void => {
      if (isDemo || isMutating) {
        return;
      }
      setPendingIntent({ mode: 'share', collection });
    },
    [isDemo, isMutating],
  );

  const requestUnshare = useCallback(
    (collection: CollectionResponse): void => {
      if (isMutating) {
        return;
      }
      setPendingIntent({ mode: 'unshare', collection });
    },
    [isMutating],
  );

  const closeIntent = useCallback((): void => {
    if (isMutating) {
      return;
    }
    setPendingIntent(null);
  }, [isMutating]);

  const confirmIntent = useCallback(async (): Promise<void> => {
    if (!pendingIntent || isMutating) {
      return;
    }

    setIsMutating(true);
    try {
      if (pendingIntent.mode === 'share') {
        const updated = await shareCollection(pendingIntent.collection.id);
        syncCollectionInCache(updated);
        setPendingIntent(null);
        toast({
          title: 'Coleção compartilhada.',
          description: 'O link público foi gerado e já pode ser copiado.',
          variant: 'success',
        });
      } else {
        const previousSlug = pendingIntent.collection.public_slug;
        const updated = await unshareCollection(pendingIntent.collection.id);
        if (previousSlug) {
          queryClient.removeQueries({ queryKey: buildPublicCollectionQueryKey(previousSlug) });
        }
        syncCollectionInCache(updated);
        setCopiedCollectionId((current) => (current === updated.id ? null : current));
        setPendingIntent(null);
        toast({
          title: 'O compartilhamento foi desativado.',
          description: 'A coleção voltou a ser privada e o link anterior foi invalidado.',
          variant: 'default',
        });
      }
    } catch (error: unknown) {
      toast({
        title:
          pendingIntent.mode === 'share'
            ? 'Não foi possível compartilhar a coleção.'
            : 'Não foi possível revogar o compartilhamento.',
        description: parseApiError(error).userMessage,
        variant: 'error',
      });
    } finally {
      setIsMutating(false);
    }
  }, [isMutating, pendingIntent, queryClient, syncCollectionInCache, toast]);

  const copyPublicLink = useCallback(
    async (collection: CollectionResponse): Promise<void> => {
      if (!collection.public_slug) {
        return;
      }
      const shareUrl = buildPublicCollectionUrl(collection.public_slug);
      try {
        await navigator.clipboard.writeText(shareUrl);
        if (copyResetTimerRef.current !== null) {
          clearTimeout(copyResetTimerRef.current);
        }
        setCopiedCollectionId(collection.id);
        copyResetTimerRef.current = setTimeout(() => {
          setCopiedCollectionId(null);
          copyResetTimerRef.current = null;
        }, 2000);
        toast({
          title: 'Link copiado.',
          description: `Endereço público de "${collection.name}" copiado para a área de transferência.`,
          variant: 'success',
        });
      } catch {
        toast({
          title: 'Não foi possível copiar o link.',
          description: 'Copie manualmente o endereço público exibido na coleção.',
          variant: 'error',
        });
      }
    },
    [toast],
  );

  return {
    isDemo,
    pendingIntent,
    isMutating,
    copiedCollectionId,
    requestShare,
    requestUnshare,
    closeIntent,
    confirmIntent,
    copyPublicLink,
  };
}
