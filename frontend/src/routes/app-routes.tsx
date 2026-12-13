import { Suspense, lazy } from 'react';
import type * as React from 'react';
import { Link, Route, Routes } from 'react-router';
import { SpinnerIcon } from '@/components/icons/icons';
import { EmptyState } from '@/components/ui/emptystate';
import { ROUTES } from '@/features/auth/auth-context';

import { GuestRoute, ProtectedRoute } from '@/features/auth/route-guards';

import { LandingPage } from '@/pages/landing-page';

const AppShell = lazy(() =>
  import('@/components/layout/app-shell').then((module) => ({ default: module.AppShell })),
);
const LoginPage = lazy(() =>
  import('@/pages/login-page').then((module) => ({ default: module.LoginPage })),
);
const RegisterPage = lazy(() =>
  import('@/pages/register-page').then((module) => ({ default: module.RegisterPage })),
);
const LibraryPage = lazy(() =>
  import('@/pages/library-page').then((module) => ({ default: module.LibraryPage })),
);
const CollectionsPage = lazy(() =>
  import('@/pages/collections-page').then((module) => ({ default: module.CollectionsPage })),
);
const CollectionDetailPage = lazy(() =>
  import('@/pages/collection-detail-page').then((module) => ({
    default: module.CollectionDetailPage,
  })),
);
const TagsPage = lazy(() =>
  import('@/pages/tags-page').then((module) => ({ default: module.TagsPage })),
);
const PublicCollectionPage = lazy(() =>
  import('@/pages/public-collection-page').then((module) => ({
    default: module.PublicCollectionPage,
  })),
);

export interface AppRoutesProps {
  enableGuardRedirects?: boolean;
}

function RouteLoadingFallback(): React.JSX.Element {
  return (
    <div
      aria-busy="true"
      aria-label="Carregando página"
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 'var(--space-3)',
        minHeight: '12rem',
        padding: 'var(--space-8) var(--space-4)',
        color: 'var(--color-muted-text)',
        fontFamily: 'var(--font-mono)',
        fontSize: 'var(--text-xs)',
        letterSpacing: '0.04em',
        textTransform: 'uppercase',
      }}
    >
      <SpinnerIcon size={18} style={{ color: 'var(--color-accent-strong)' }} />
      <span>Carregando...</span>
    </div>
  );
}

function NotFoundPage(): React.JSX.Element {
  return (
    <main style={{ padding: 'var(--space-10) var(--space-6)', maxWidth: '48rem', margin: '0 auto' }}>
      <EmptyState
        eyebrow="404"
        title="Página não encontrada"
        description="O endereço acessado não existe ou foi movido."
        action={
          <Link
            to={ROUTES.HOME}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              minHeight: '2.5rem',
              padding: 'var(--space-2) var(--space-4)',
              border: '1px solid var(--color-rule)',
              backgroundColor: 'var(--color-ink)',
              color: 'var(--color-on-accent)',
              fontSize: 'var(--text-sm)',
              fontWeight: 700,
              textDecoration: 'none',
            }}
          >
            Voltar para o início
          </Link>
        }
      />
    </main>
  );
}

export function AppRoutes({ enableGuardRedirects = true }: AppRoutesProps): React.JSX.Element {
  return (
    <Suspense fallback={<RouteLoadingFallback />}>
    <Routes>
      <Route path={ROUTES.HOME} element={<LandingPage />} />

      <Route element={<GuestRoute enableRedirect={enableGuardRedirects} />}>
        <Route path={ROUTES.LOGIN} element={<LoginPage />} />
        <Route path={ROUTES.REGISTER} element={<RegisterPage />} />
      </Route>

      <Route element={<ProtectedRoute enableRedirect={enableGuardRedirects} />}>
        
        <Route element={<AppShell />}>
          
          <Route path={ROUTES.LIBRARY} element={<LibraryPage />} />
        
          <Route path={ROUTES.COLLECTIONS} element={<CollectionsPage />} />
          
          <Route path={ROUTES.COLLECTION_DETAIL} element={<CollectionDetailPage />} />

          <Route path={ROUTES.TAGS} element={<TagsPage />} />
        
        </Route>
      
      </Route>

      <Route path={ROUTES.PUBLIC_COLLECTION} element={<PublicCollectionPage />} />

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
    </Suspense>
    
  );
}