import { useEffect } from 'react';

export interface DocumentMetadataOptions {
  title: string | null;
  robots?: string | null;
}

export function useDocumentMetadata({ title, robots }: DocumentMetadataOptions): void {
  useEffect(() => {
    if (title === null) {
      return;
    }
    const previousTitle = document.title;
    document.title = title;
    return () => {
      document.title = previousTitle;
    };
  }, [title]);

  useEffect(() => {
    if (!robots) {
      return;
    }
    const meta = document.createElement('meta');
    meta.name = 'robots';
    meta.content = robots;
    meta.dataset.linkvaultManaged = 'true';
    document.head.appendChild(meta);
    return () => {
      meta.remove();
    };
  }, [robots]);
}
