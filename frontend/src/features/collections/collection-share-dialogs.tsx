import type * as React from 'react';
import { ConfirmDialog } from '@/components/ui/confirmdialog';
import type { CollectionShareIntent } from './use-collection-sharing';

export interface CollectionShareDialogsProps {
  intent: CollectionShareIntent;
  isLoading: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}

export function CollectionShareDialogs({
  intent,
  isLoading,
  onClose,
  onConfirm,
}: CollectionShareDialogsProps): React.JSX.Element {
  const shareTarget = intent?.mode === 'share' ? intent.collection : null;
  const unshareTarget = intent?.mode === 'unshare' ? intent.collection : null;

  return (
    <>
      <ConfirmDialog
        open={shareTarget !== null}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) {
            onClose();
          }
        }}
        title="Tornar coleção pública?"
        description={
          shareTarget
            ? `Qualquer pessoa com o link gerado poderá visualizar "${shareTarget.name}" e os links associados sem precisar criar uma conta.`
            : 'Qualquer pessoa com o link gerado poderá visualizar esta coleção.'
        }
        consequence="Suas notas pessoais, seu e-mail e as demais coleções privadas nunca serão exibidos na página pública."
        confirmLabel="Tornar pública"
        tone="default"
        isLoading={isLoading}
        onConfirm={onConfirm}
      />

      <ConfirmDialog
        open={unshareTarget !== null}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) {
            onClose();
          }
        }}
        title="Revogar compartilhamento?"
        description={
          unshareTarget
            ? `A coleção "${unshareTarget.name}" voltará a ser privada e deixará de ficar acessível pelo link público atual.`
            : 'Esta coleção voltará a ser privada.'
        }
        consequence="O link público atual será invalidado permanentemente. Se você compartilhar novamente no futuro, um novo endereço será gerado."
        confirmLabel="Tornar privada"
        tone="danger"
        isLoading={isLoading}
        onConfirm={onConfirm}
      />
    </>
  );
}
