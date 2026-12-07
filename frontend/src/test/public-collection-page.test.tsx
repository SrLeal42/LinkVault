import type * as React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import {
  Link,
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  type MemoryRouterProps,
} from 'react-router';
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { server, restoreRequest } = await vi.hoisted(async () => {
  const OriginalRequest = globalThis.Request;

  class RelativeUrlRequest extends OriginalRequest {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      if (typeof input === 'string' && input.startsWith('/')) {
        const origin =
          typeof window !== 'undefined' && window.location.origin !== 'null'
            ? window.location.origin
            : 'http://localhost';
        super(`${origin}${input}`, init);
        return;
      }
      super(input, init);
    }
  }

  globalThis.Request = RelativeUrlRequest;

  const { setupServer } = await import('msw/node');
  const { http: mswHttp, HttpResponse: MswHttpResponse } = await import('msw');

  const mswServer = setupServer(
    mswHttp.get('*/api/auth/me', () => {
      return MswHttpResponse.json(
        {
          type: 'urn:linkvault:error:unauthorized',
          title: 'Não autenticado',
          status: 401,
          detail: 'Sessão ausente ou expirada.',
        },
        { status: 401 },
      );
    }),
  );

  mswServer.listen({ onUnhandledFrame: 'error' });

  return {
    server: mswServer,
    restoreRequest: () => {
      globalThis.Request = OriginalRequest;
    },
  };
});

import { setCsrfToken } from '@/api/client';
import { ToastProvider } from '@/components/ui/toast';
import { ROUTES } from '@/features/auth/auth-context';
import { AuthProvider } from '@/features/auth/auth-provider';
import {
  isSafeExternalUrl,
  type PublicCollectionResponse,
  type PublicLinkListResponse,
  type PublicLinkResponse,
} from '@/features/public/public-collection-api';
import {
  PublicCollectionPage,
  type PublicCollectionPageProps,
} from '@/pages/public-collection-page';

const SLUG_MAIN = 'Xk3m9Qp2LwZr7A';
const SLUG_SECOND = 'Bn7v4Kt9WpLm2Q';

const PUBLIC_COLLECTION: PublicCollectionResponse = {
  name: 'Arquitetura & Web Moderna',
  description: 'Referências selecionadas sobre protocolos HTTP, React e segurança.',
  public_slug: SLUG_MAIN,
  owner_name: 'Helena Costa',
  link_count: 2,
  tags: [
    { name: 'react', link_count: 3 },
    { name: 'seguranca', link_count: 1 },
  ],
  created_at: '2026-11-10T10:00:00Z',
  updated_at: '2026-11-18T15:30:00Z',
};

const PUBLIC_LINK_REACT: PublicLinkResponse = {
  id: '01933b2e-dddd-7000-8000-000000000001',
  url: 'https://www.react.dev/learn',
  title: 'React — Documentação Oficial',
  description: 'Guia prático de componentes, estado e efeitos.',
  tags: ['react'],
  created_at: '2026-11-15T12:00:00Z',
  updated_at: '2026-11-17T12:00:00Z',
};

const PUBLIC_LINK_OWASP: PublicLinkResponse = {
  id: '01933b2e-dddd-7000-8000-000000000002',
  url: 'https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html',
  title: 'OWASP — Prevenção contra CSRF',
  description: 'Camadas de defesa com SameSite e Synchronizer Token.',
  tags: ['seguranca'],
  created_at: '2026-11-14T12:00:00Z',
  updated_at: '2026-11-16T12:00:00Z',
};

const PUBLIC_LINKS: PublicLinkResponse[] = [PUBLIC_LINK_REACT, PUBLIC_LINK_OWASP];

function LocationEcho(): React.JSX.Element {
  const location = useLocation();
  return <p data-testid="location-full">{`${location.pathname}${location.search}`}</p>;
}

interface RenderPublicPageOptions {
  initialEntries?: MemoryRouterProps['initialEntries'];
  pageProps?: PublicCollectionPageProps;
  extraToolbarNode?: React.ReactNode;
}

function renderPublicPage({
  initialEntries = [`/c/${SLUG_MAIN}`],
  pageProps = { searchDebounceMs: 30, maxRetries: 0 },
  extraToolbarNode,
}: RenderPublicPageOptions = {}) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider defaultDurationMs={60_000}>
        <MemoryRouter initialEntries={initialEntries}>
          <AuthProvider>
            {extraToolbarNode}
            <Routes>
              <Route path={ROUTES.HOME} element={<h1>Página Inicial</h1>} />
              <Route path={ROUTES.LIBRARY} element={<h1>Minha Biblioteca</h1>} />
              <Route
                path={ROUTES.PUBLIC_COLLECTION}
                element={<PublicCollectionPage {...pageProps} />}
              />
            </Routes>
            <LocationEcho />
          </AuthProvider>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function installDefaultPublicHandlers(
  collection: PublicCollectionResponse = PUBLIC_COLLECTION,
  links: PublicLinkResponse[] = PUBLIC_LINKS,
) {
  const capturedLinksQueries: URLSearchParams[] = [];

  server.use(
    http.get('*/api/public/collections/:slug', () => HttpResponse.json(collection)),
    http.get('*/api/public/collections/:slug/links', ({ request }) => {
      const searchParams = new URL(request.url).searchParams;
      capturedLinksQueries.push(new URLSearchParams(searchParams));

      const q = searchParams.get('q')?.trim().toLowerCase() ?? '';
      const tag = searchParams.get('tag')?.trim().toLowerCase() ?? '';

      const filtered = links.filter((item) => {
        const matchesQ =
          q.length === 0 ||
          item.title.toLowerCase().includes(q) ||
          (item.description?.toLowerCase().includes(q) ?? false);
        const matchesTag =
          tag.length === 0 || item.tags.some((t) => t.toLowerCase() === tag);
        return matchesQ && matchesTag;
      });

      return HttpResponse.json<PublicLinkListResponse>({
        items: filtered,
        next_cursor: null,
      });
    }),
  );

  return { capturedLinksQueries };
}

beforeEach(() => {
  setCsrfToken(null);
  document.title = 'LinkVault';
});

afterEach(() => {
  server.resetHandlers();
  setCsrfToken(null);
  document.head.querySelectorAll('meta[data-linkvault-managed="true"]').forEach((el) => {
    el.remove();
  });
  document.title = 'LinkVault';
});

afterAll(() => {
  server.close();
  restoreRequest();
});

describe('PublicCollectionPage (/c/:slug)', () => {
  it('renderiza metadados públicos, curador, links externos seguros e nenhum controle administrativo ou nota privada', async () => {
    installDefaultPublicHandlers();

    renderPublicPage();

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();
    expect(screen.getByText(PUBLIC_COLLECTION.description ?? '')).toBeInTheDocument();
    expect(screen.getByText('Pública')).toBeInTheDocument();
    expect(screen.getByText('002 LINKS')).toBeInTheDocument();
    expect(screen.getByText('CURADORIA DE Helena Costa')).toBeInTheDocument();

    const reactAnchor = await screen.findByRole('link', {
      name: /React — Documentação Oficial/i,
    });
    expect(reactAnchor).toHaveAttribute('href', 'https://www.react.dev/learn');
    expect(reactAnchor).toHaveAttribute('target', '_blank');
    expect(reactAnchor).toHaveAttribute('rel', 'noopener noreferrer');
    expect(screen.getByText('react.dev')).toBeInTheDocument();

    // Somente leitura: sem controles privados ou vazamento de nota privada
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /adicionar link/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /associar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /revogar/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/nota privada/i)).not.toBeInTheDocument();
  });

  it('omite o metadado de curadoria quando owner_name é null ou vazio', async () => {
    installDefaultPublicHandlers({
      ...PUBLIC_COLLECTION,
      owner_name: null,
    });

    renderPublicPage();

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/CURADORIA DE/i)).not.toBeInTheDocument();
  });

  it('sincroniza pesquisa com ?q= na URL, envia parâmetro à API e permite limpar a pesquisa', async () => {
    const { capturedLinksQueries } = installDefaultPublicHandlers();
    const user = userEvent.setup();

    renderPublicPage({ pageProps: { searchDebounceMs: 300, maxRetries: 0 } });

    expect(await screen.findByText('React — Documentação Oficial')).toBeInTheDocument();

    const searchInput = screen.getByRole('searchbox', { name: 'Pesquisar links na coleção' });
    await user.type(searchInput, 'OWASP');
    await user.click(screen.getByRole('button', { name: 'Pesquisar' }));

    await waitFor(() => {
      expect(screen.getByTestId('location-full')).toHaveTextContent(`/c/${SLUG_MAIN}?q=OWASP`);
    });
    await waitFor(() => {
      expect(capturedLinksQueries.some((params) => params.get('q') === 'OWASP')).toBe(true);
    });
    expect(screen.queryByText('React — Documentação Oficial')).not.toBeInTheDocument();
    expect(screen.getByText('OWASP — Prevenção contra CSRF')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Limpar pesquisa' }));

    await waitFor(() => {
      expect(screen.getByTestId('location-full')).toHaveTextContent(`/c/${SLUG_MAIN}`);
    });
    expect(await screen.findByText('React — Documentação Oficial')).toBeInTheDocument();
  });

  it('filtra por tag via Select (#nome · N), alterna tag clicando no card com aria-pressed e limpa filtros', async () => {
    const { capturedLinksQueries } = installDefaultPublicHandlers();
    const user = userEvent.setup();

    renderPublicPage();

    expect(await screen.findByText('React — Documentação Oficial')).toBeInTheDocument();

    const tagSelect = screen.getByLabelText('Tag');
    expect(within(tagSelect).getByRole('option', { name: '#react · 3' })).toBeInTheDocument();
    expect(within(tagSelect).getByRole('option', { name: '#seguranca · 1' })).toBeInTheDocument();

    await user.selectOptions(tagSelect, 'react');

    await waitFor(() => {
      expect(screen.getByTestId('location-full')).toHaveTextContent(`/c/${SLUG_MAIN}?tag=react`);
    });
    expect(capturedLinksQueries.some((params) => params.get('tag') === 'react')).toBe(true);

    const cardTagButton = await screen.findByRole('button', { name: '#react' });
    expect(cardTagButton).toHaveAttribute('aria-pressed', 'true');

    // Clicar na mesma tag desativa o filtro
    await user.click(cardTagButton);
    await waitFor(() => {
      expect(screen.getByTestId('location-full')).toHaveTextContent(`/c/${SLUG_MAIN}`);
    });

    // Ativar tag pelo card + busca e limpar tudo com "Limpar filtros"
    const owaspTagButton = await screen.findByRole('button', { name: '#seguranca' });
    expect(owaspTagButton).toHaveAttribute('aria-pressed', 'false');
    await user.click(owaspTagButton);

    const searchInput = screen.getByRole('searchbox', { name: 'Pesquisar links na coleção' });
    await user.type(searchInput, 'CSRF');
    await user.click(screen.getByRole('button', { name: 'Pesquisar' }));

    await waitFor(() => {
      expect(screen.getByTestId('location-full')).toHaveTextContent('q=CSRF');
      expect(screen.getByTestId('location-full')).toHaveTextContent('tag=seguranca');
    });

    await user.click(screen.getByRole('button', { name: 'Limpar filtros' }));

    await waitFor(() => {
      expect(screen.getByTestId('location-full')).toHaveTextContent(`/c/${SLUG_MAIN}`);
    });
    expect(searchInput).toHaveValue('');
    expect(tagSelect).toHaveValue('');
  });

  it('preserva tag não listada vinda da URL (?tag=foo) no Select e exibe estado de pesquisa sem resultados', async () => {
    installDefaultPublicHandlers();

    renderPublicPage({ initialEntries: [`/c/${SLUG_MAIN}?tag=foo`] });

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Nenhum link corresponde à pesquisa.' }),
    ).toBeInTheDocument();

    const tagSelect = screen.getByLabelText('Tag');
    expect(within(tagSelect).getByRole('option', { name: '#foo' })).toBeInTheDocument();
    expect(tagSelect).toHaveValue('foo');
  });

  it('diferencia coleção pública vazia de pesquisa sem resultados', async () => {
    installDefaultPublicHandlers({ ...PUBLIC_COLLECTION, link_count: 0, tags: [] }, []);

    renderPublicPage();

    expect(
      await screen.findByRole('heading', {
        level: 2,
        name: 'Esta coleção ainda não possui links públicos.',
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /adicionar link/i }),
    ).not.toBeInTheDocument();
  });

  it('acumula páginas por cursor e reinicia paginação sem enviar cursor antigo ao trocar ordenação', async () => {
    const capturedParams: URLSearchParams[] = [];

    server.use(
      http.get('*/api/public/collections/:slug', () => HttpResponse.json(PUBLIC_COLLECTION)),
      http.get('*/api/public/collections/:slug/links', ({ request }) => {
        const searchParams = new URL(request.url).searchParams;
        capturedParams.push(new URLSearchParams(searchParams));

        const cursor = searchParams.get('cursor');
        const sort = searchParams.get('sort') ?? 'created_desc';

        if (sort === 'title_asc') {
          return HttpResponse.json<PublicLinkListResponse>({
            items: [PUBLIC_LINK_OWASP, PUBLIC_LINK_REACT],
            next_cursor: null,
          });
        }

        if (cursor === 'cursor-pagina-2') {
          return HttpResponse.json<PublicLinkListResponse>({
            items: [PUBLIC_LINK_OWASP],
            next_cursor: null,
          });
        }

        return HttpResponse.json<PublicLinkListResponse>({
          items: [PUBLIC_LINK_REACT],
          next_cursor: 'cursor-pagina-2',
        });
      }),
    );

    const user = userEvent.setup();
    renderPublicPage({ initialEntries: [`/c/${SLUG_MAIN}?q=doc&tag=react`] });

    expect(await screen.findByText('React — Documentação Oficial')).toBeInTheDocument();
    expect(screen.queryByText('OWASP — Prevenção contra CSRF')).not.toBeInTheDocument();
    expect(screen.getByText(/EXIBINDO 001 REFERÊNCIA · MAIS ITENS DISPONÍVEIS/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Carregar mais referências' }));

    expect(await screen.findByText('OWASP — Prevenção contra CSRF')).toBeInTheDocument();
    expect(screen.getByText('React — Documentação Oficial')).toBeInTheDocument();

    const secondCall = capturedParams[1];
    expect(secondCall?.get('cursor')).toBe('cursor-pagina-2');
    expect(secondCall?.get('q')).toBe('doc');
    expect(secondCall?.get('tag')).toBe('react');

    // Trocar ordenação cria nova queryKey sem enviar o cursor anterior
    const sortSelect = screen.getByLabelText('Ordenar por');
    await user.selectOptions(sortSelect, 'title_asc');

    await waitFor(() => {
      expect(
        capturedParams.some(
          (params) => params.get('sort') === 'title_asc' && !params.has('cursor'),
        ),
      ).toBe(true);
    });
  });

  it('exibe estado indisponível em 404 na coleção sem fazer retry nem expor dados do proprietário', async () => {
    let collectionRequests = 0;

    server.use(
      http.get('*/api/public/collections/:slug', () => {
        collectionRequests += 1;
        return HttpResponse.json(
          {
            type: 'urn:linkvault:error:not_found',
            title: 'Recurso não encontrado',
            status: 404,
            detail: 'Coleção pública não encontrada.',
          },
          { status: 404 },
        );
      }),
    );

    renderPublicPage({
      pageProps: { searchDebounceMs: 0, maxRetries: 3, retryDelayMs: 0 },
    });

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Esta coleção não está disponível.' }),
    ).toBeInTheDocument();
    expect(collectionRequests).toBe(1);
    expect(document.title).toBe('Coleção indisponível · LinkVault');
    expect(screen.queryByText(/CURADORIA DE/i)).not.toBeInTheDocument();
  });

  it('transiciona para estado indisponível quando a listagem de links retorna 404 após revogação no meio da sessão', async () => {
    let isRevoked = false;

    server.use(
      http.get('*/api/public/collections/:slug', () => HttpResponse.json(PUBLIC_COLLECTION)),
      http.get('*/api/public/collections/:slug/links', () => {
        if (isRevoked) {
          return HttpResponse.json(
            {
              type: 'urn:linkvault:error:not_found',
              title: 'Recurso não encontrado',
              status: 404,
              detail: 'Coleção pública não encontrada.',
            },
            { status: 404 },
          );
        }
        return HttpResponse.json<PublicLinkListResponse>({
          items: PUBLIC_LINKS,
          next_cursor: null,
        });
      }),
    );

    const user = userEvent.setup();
    renderPublicPage();

    expect(await screen.findByText('React — Documentação Oficial')).toBeInTheDocument();

    isRevoked = true;
    await user.selectOptions(screen.getByLabelText('Ordenar por'), 'created_asc');

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Esta coleção não está disponível.' }),
    ).toBeInTheDocument();
  });

  it('supera falha transitória 503 de cold start com retry automático', async () => {
    let attempts = 0;

    server.use(
      http.get('*/api/public/collections/:slug', () => {
        attempts += 1;
        if (attempts === 1) {
          return HttpResponse.json(
            {
              type: 'urn:linkvault:error:service_unavailable',
              title: 'Serviço indisponível',
              status: 503,
              detail: 'Servidor iniciando.',
            },
            { status: 503 },
          );
        }
        return HttpResponse.json(PUBLIC_COLLECTION);
      }),
      http.get('*/api/public/collections/:slug/links', () =>
        HttpResponse.json<PublicLinkListResponse>({ items: PUBLIC_LINKS, next_cursor: null }),
      ),
    );

    renderPublicPage({
      pageProps: { searchDebounceMs: 0, maxRetries: 1, retryDelayMs: 0 },
    });

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();
    expect(attempts).toBe(2);
  });

  it('exibe alerta recuperável com "Tentar novamente" quando 503 persiste na coleção ou na listagem de links', async () => {
    let shouldFailCollection = true;
    let shouldFailLinks = true;

    server.use(
      http.get('*/api/public/collections/:slug', () => {
        if (shouldFailCollection) {
          return HttpResponse.json(
            {
              type: 'urn:linkvault:error:service_unavailable',
              title: 'Serviço indisponível',
              status: 503,
              detail: 'Indisponibilidade temporária.',
            },
            { status: 503 },
          );
        }
        return HttpResponse.json(PUBLIC_COLLECTION);
      }),
      http.get('*/api/public/collections/:slug/links', () => {
        if (shouldFailLinks) {
          return HttpResponse.json(
            {
              type: 'urn:linkvault:error:service_unavailable',
              title: 'Serviço indisponível',
              status: 503,
              detail: 'Falha ao consultar links.',
            },
            { status: 503 },
          );
        }
        return HttpResponse.json<PublicLinkListResponse>({
          items: PUBLIC_LINKS,
          next_cursor: null,
        });
      }),
    );

    const user = userEvent.setup();
    renderPublicPage({ pageProps: { searchDebounceMs: 30, maxRetries: 0 } });

    const collectionAlertBox = await screen.findByRole('alert');
    expect(collectionAlertBox).toBeInTheDocument();

    shouldFailCollection = false;
    await user.click(within(collectionAlertBox).getByRole('button', { name: 'Tentar novamente' }));

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();

    const linksAlertBox = await screen.findByRole('alert');
    expect(linksAlertBox).toHaveTextContent('Não foi possível carregar os links.');

    shouldFailLinks = false;
    await user.click(within(linksAlertBox).getByRole('button', { name: 'Tentar novamente' }));

    expect(await screen.findByText('React — Documentação Oficial')).toBeInTheDocument();
  });

  it('exibe aviso não bloqueante de cold start (role="status") após atraso e o remove ao concluir', async () => {
    server.use(
      http.get('*/api/public/collections/:slug', async () => {
        await delay(150);
        return HttpResponse.json(PUBLIC_COLLECTION);
      }),
      http.get('*/api/public/collections/:slug/links', () =>
        HttpResponse.json<PublicLinkListResponse>({ items: PUBLIC_LINKS, next_cursor: null }),
      ),
    );

    renderPublicPage({
      pageProps: { searchDebounceMs: 0, coldStartThresholdMs: 20, maxRetries: 0 },
    });

    const coldStartBanner = await screen.findByRole('status');
    expect(coldStartBanner).toHaveTextContent(/iniciando o servidor de demonstração/i);

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('alterna CTA da topbar entre "Conhecer o LinkVault" (visitante) e "Acessar minha biblioteca" (autenticado)', async () => {
    installDefaultPublicHandlers();

    const firstRender = renderPublicPage();
    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();

    const visitorTopbar = screen.getByRole('banner');
    const visitorCta = within(visitorTopbar).getByRole('link', { name: 'Conhecer o LinkVault' });
    expect(visitorCta).toHaveAttribute('href', '/');

    firstRender.unmount();

    server.use(
      http.get('*/api/auth/me', () =>
        HttpResponse.json({
          user: {
            id: '01933b2e-1111-7000-8000-000000000001',
            email: 'curador@linkvault.dev',
            name: 'Curador Autenticado',
            is_demo: false,
            expires_at: null,
            created_at: '2026-11-10T10:00:00Z',
          },
          csrf_token: 'csrf-public-test',
        }),
      ),
    );

    renderPublicPage();

    const authTopbar = await screen.findByRole('banner');
    const libraryCta = await within(authTopbar).findByRole('link', {
      name: 'Acessar minha biblioteca',
    });
    expect(libraryCta).toHaveAttribute('href', '/library');
  });

  it('define document.title e meta robots="noindex" na rota pública e restaura ambos ao desmontar', async () => {
    document.title = 'Título Anterior';
    installDefaultPublicHandlers();

    const { unmount } = renderPublicPage();

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(document.title).toBe(`${PUBLIC_COLLECTION.name} · LinkVault`);
    });
    const robotsMeta = document.head.querySelector('meta[name="robots"]');
    expect(robotsMeta).not.toBeNull();
    expect(robotsMeta).toHaveAttribute('content', 'noindex');

    unmount();

    expect(document.title).toBe('Título Anterior');
    expect(document.head.querySelector('meta[name="robots"]')).toBeNull();
  });

  it('bloqueia renderização de âncora clicável para URLs com esquema inseguro (defesa em profundidade)', async () => {
    expect(isSafeExternalUrl('https://react.dev')).toBe(true);
    expect(isSafeExternalUrl('http://localhost:8000')).toBe(true);
    expect(isSafeExternalUrl('javascript:alert(1)')).toBe(false);
    expect(isSafeExternalUrl('data:text/html,<script>alert(1)</script>')).toBe(false);

    installDefaultPublicHandlers(PUBLIC_COLLECTION, [
      {
        id: '01933b2e-dddd-7000-8000-000000000099',
        url: 'javascript:alert(1)',
        title: 'Payload Inseguro',
        description: 'Não deve gerar tag <a>.',
        tags: [],
        created_at: '2026-11-15T12:00:00Z',
        updated_at: '2026-11-15T12:00:00Z',
      },
    ]);

    renderPublicPage();

    expect(await screen.findByText('Payload Inseguro')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Payload Inseguro/i })).not.toBeInTheDocument();
  });

  it('reinicia o rascunho de busca e carrega a nova coleção ao navegar de /c/A para /c/B', async () => {
    server.use(
      http.get('*/api/public/collections/:slug', ({ params }) => {
        if (params.slug === SLUG_SECOND) {
          return HttpResponse.json<PublicCollectionResponse>({
            ...PUBLIC_COLLECTION,
            name: 'Banco de Dados Relacional',
            public_slug: SLUG_SECOND,
            link_count: 1,
            tags: [{ name: 'postgres', link_count: 1 }],
          });
        }
        return HttpResponse.json(PUBLIC_COLLECTION);
      }),
      http.get('*/api/public/collections/:slug/links', ({ params }) => {
        if (params.slug === SLUG_SECOND) {
          return HttpResponse.json<PublicLinkListResponse>({
            items: [
              {
                id: '01933b2e-dddd-7000-8000-000000000055',
                url: 'https://www.postgresql.org/docs/',
                title: 'PostgreSQL 17 Manual',
                description: 'Documentação oficial do PostgreSQL.',
                tags: ['postgres'],
                created_at: '2026-11-18T10:00:00Z',
                updated_at: '2026-11-18T10:00:00Z',
              },
            ],
            next_cursor: null,
          });
        }
        return HttpResponse.json<PublicLinkListResponse>({
          items: PUBLIC_LINKS,
          next_cursor: null,
        });
      }),
    );

    const user = userEvent.setup();
    renderPublicPage({
      initialEntries: [`/c/${SLUG_MAIN}`],
      pageProps: { searchDebounceMs: 60_000, maxRetries: 0 },
      extraToolbarNode: <Link to={`/c/${SLUG_SECOND}`}>Ir para coleção B</Link>,
    });

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();

    const searchInputA = screen.getByRole('searchbox', { name: 'Pesquisar links na coleção' });
    await user.type(searchInputA, 'rascunho não submetido');
    expect(searchInputA).toHaveValue('rascunho não submetido');

    await user.click(screen.getByRole('link', { name: 'Ir para coleção B' }));

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Banco de Dados Relacional' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('PostgreSQL 17 Manual')).toBeInTheDocument();
    expect(screen.getByRole('searchbox', { name: 'Pesquisar links na coleção' })).toHaveValue('');
  });

  it('ignora campos privados extras se presentes em payload inesperado sem vazar no DOM ou título', async () => {
    const leakedEmail = 'dono.secreto.vaza@linkvault.io';
    const leakedNote = 'nota_secreta_payload_degradado';
    const leakedUserId = '01933b2e-9999-7000-8000-ffffffffffff';
    const leakedHash = '$argon2id$v=19$m=19456,t=2,p=1$segredo';

    server.use(
      http.get('*/api/public/collections/:slug', () =>
        HttpResponse.json({
          ...PUBLIC_COLLECTION,
          email: leakedEmail,
          user_id: leakedUserId,
          password_hash: leakedHash,
        }),
      ),
      http.get('*/api/public/collections/:slug/links', () =>
        HttpResponse.json({
          items: [
            {
              ...PUBLIC_LINK_REACT,
              notes: leakedNote,
              user_id: leakedUserId,
              collection_id: '01933b2e-8888-7000-8000-eeeeeeeeeeee',
            },
          ],
          next_cursor: null,
        }),
      ),
    );

    renderPublicPage();

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();
    expect(await screen.findByText(PUBLIC_LINK_REACT.title)).toBeInTheDocument();

    const fullHtml = document.documentElement.innerHTML;
    expect(fullHtml).not.toContain(leakedEmail);
    expect(fullHtml).not.toContain(leakedNote);
    expect(fullHtml).not.toContain(leakedUserId);
    expect(fullHtml).not.toContain(leakedHash);
    expect(document.title).not.toContain(leakedEmail);
  });

  it('não preserva nem vaza dados da coleção pública anterior ao navegar para slug privado/revogado (404)', async () => {
    const revokedSlug = 'slug-revogado-404';

    server.use(
      http.get('*/api/public/collections/:slug', ({ params }) => {
        if (params.slug === revokedSlug) {
          return HttpResponse.json(
            {
              type: 'urn:linkvault:error:not_found',
              title: 'Recurso não encontrado',
              status: 404,
              detail: 'Coleção pública não encontrada.',
            },
            { status: 404 },
          );
        }
        return HttpResponse.json(PUBLIC_COLLECTION);
      }),
      http.get('*/api/public/collections/:slug/links', () =>
        HttpResponse.json<PublicLinkListResponse>({
          items: PUBLIC_LINKS,
          next_cursor: null,
        }),
      ),
    );

    const user = userEvent.setup();
    renderPublicPage({
      initialEntries: [`/c/${SLUG_MAIN}`],
      pageProps: { searchDebounceMs: 30, maxRetries: 0 },
      extraToolbarNode: <Link to={`/c/${revokedSlug}`}>Ir para slug revogado</Link>,
    });

    expect(
      await screen.findByRole('heading', { level: 1, name: PUBLIC_COLLECTION.name }),
    ).toBeInTheDocument();
    expect(screen.getByText('CURADORIA DE Helena Costa')).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: 'Ir para slug revogado' }));

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Esta coleção não está disponível.' }),
    ).toBeInTheDocument();
    expect(screen.queryByText(PUBLIC_COLLECTION.name)).not.toBeInTheDocument();
    expect(screen.queryByText(/Helena Costa/i)).not.toBeInTheDocument();
    expect(screen.queryByText(PUBLIC_LINK_REACT.title)).not.toBeInTheDocument();
    expect(document.title).toBe('Coleção indisponível · LinkVault');
  });
});
