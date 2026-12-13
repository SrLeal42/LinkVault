import type * as React from 'react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { parseApiError } from '@/api/errors';
import {
  AlertCircleIcon,
  ArrowRightIcon,
  ExternalLinkIcon,
  FolderIcon,
  GlobeIcon,
  KeyIcon,
  LockIcon,
  SpinnerIcon,
  TagIcon,
} from '@/components/icons/icons';
import { Button } from '@/components/ui/button';
import { useToast } from '@/components/ui/toast-context';
import { ROUTES, useAuth } from '@/features/auth/auth-context';
import {
  resolvePublicDemoCollectionPath,
  useBackendWarmup,
  type UseBackendWarmupOptions,
} from '@/features/landing/use-backend-warmup';
import styles from './landing-page.module.css';

export interface LandingPageProps {
  warmupOptions?: UseBackendWarmupOptions;
}

interface SampleLinkItem {
  code: string;
  url: string;
  title: string;
  domain: string;
  collection: string;
  description: string;
  tags: readonly string[];
}

const SAMPLE_CURATION: readonly SampleLinkItem[] = [
  {
    code: 'REF.01',
    url: 'https://fastapi.tiangolo.com/tutorial/dependencies/',
    title: 'FastAPI — Injeção de Dependências e Segurança',
    domain: 'fastapi.tiangolo.com',
    collection: 'Backend & APIs',
    description: 'Guia oficial sobre dependências reutilizáveis para autenticação e escopo.',
    tags: ['python', 'fastapi', 'seguranca'],
  },
  {
    code: 'REF.02',
    url: 'https://www.postgresql.org/docs/current/pgtrgm.html',
    title: 'PostgreSQL — Extensão pg_trgm e Índices GIN',
    domain: 'postgresql.org',
    collection: 'Banco de Dados & Infra',
    description: 'Documentação oficial de busca textual tolerante a erros por trigramas.',
    tags: ['postgresql', 'python'],
  },
  {
    code: 'REF.03',
    url: 'https://react.dev/learn/synchronizing-with-effects',
    title: 'React Docs — Arquitetura de Componentes e Estado',
    domain: 'react.dev',
    collection: 'Frontend & UI',
    description: 'Boas práticas oficiais para separar estado de interface e cache de dados.',
    tags: ['react', 'typescript'],
  },
  {
    code: 'REF.04',
    url: 'https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html',
    title: 'OWASP — Password Storage & Sessões Server-Side',
    domain: 'cheatsheetseries.owasp.org',
    collection: 'Backend & APIs',
    description: 'Recomendações de custo Argon2id e proteção em camadas contra CSRF.',
    tags: ['seguranca', 'fastapi'],
  },
];

function extractErrorMessage(error: unknown): string {
  if (
    typeof error === 'object' &&
    error !== null &&
    'userMessage' in error &&
    typeof error.userMessage === 'string' &&
    error.userMessage.trim().length > 0
  ) {
    return error.userMessage;
  }
  if (error instanceof Error && error.message.trim().length > 0) {
    return error.message;
  }
  return parseApiError(error).userMessage;
}

export function LandingPage({ warmupOptions }: LandingPageProps = {}): React.JSX.Element {
  const { user, isAuthenticated, isDemo, isLoading: isAuthLoading, loginDemo } = useAuth();
  const { toast } = useToast();
  const navigate = useNavigate();
  const { isColdStartSlow } = useBackendWarmup(warmupOptions);

  const [isStartingDemo, setIsStartingDemo] = useState(false);
  const [demoErrorMessage, setDemoErrorMessage] = useState<string | null>(null);

  const publicPreviewPath = resolvePublicDemoCollectionPath();
  const trimmedName = user?.name?.trim();
  const sessionDisplayName = trimmedName && trimmedName.length > 0 ? trimmedName : user?.email;

  const handleStartDemo = async (): Promise<void> => {
    if (isStartingDemo || isAuthLoading) {
      return;
    }

    setIsStartingDemo(true);
    setDemoErrorMessage(null);

    try {
      await loginDemo();
      toast({
        title: 'Sessão de demonstração iniciada.',
        description: 'Explore a biblioteca pré-populada com links, tags e coleções.',
        variant: 'success',
      });
      await navigate(ROUTES.LIBRARY);
    } catch (error: unknown) {
      const friendlyMessage = extractErrorMessage(error);
      setDemoErrorMessage(friendlyMessage);
      toast({
        title: 'Não foi possível iniciar a demonstração',
        description: friendlyMessage,
        variant: 'error',
      });
    } finally {
      setIsStartingDemo(false);
    }
  };

  return (
    <div className={styles.page}>
      <header className={styles.topbar}>
        <div className={styles.topbarInner}>
          <div className={styles.brandMark}>
            <span className={styles.brandStamp} aria-hidden="true">
              LV
            </span>
            <div className={styles.brandTextGroup}>
              <h1 className={styles.brandTitle}>LinkVault</h1>
              <span className={styles.brandTag}>ARQUIVO DIGITAL // CATÁLOGO PESSOAL</span>
            </div>
          </div>

          <nav className={styles.topbarNav} aria-label="Navegação principal">
            {isAuthenticated && user ? (
              <>
                <span className={styles.sessionBadge}>
                  {sessionDisplayName}
                  {isDemo ? ' · DEMO 24H' : ''}
                </span>
                <Link to={ROUTES.LIBRARY} className={styles.linkButtonPrimary}>
                  <span>Acessar minha biblioteca</span>
                  <ArrowRightIcon size={16} />
                </Link>
              </>
            ) : (
              <>
                <Link to={ROUTES.LOGIN} className={styles.linkButtonOutline}>
                  Entrar
                </Link>
                <Link to={ROUTES.REGISTER} className={styles.linkButtonPrimary}>
                  <span>Começar agora</span>
                  <ArrowRightIcon size={15} />
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>

      {isColdStartSlow && (
        <div className={styles.coldStartBanner} role="status" aria-live="polite">
          <div className={styles.coldStartInner}>
            <SpinnerIcon size={16} className={styles.coldStartSpinner} />
            <span>
              Estamos iniciando o servidor de demonstração. Em hospedagem gratuita, a primeira
              conexão pode levar até um minuto — você já pode explorar a página enquanto preparamos
              o ambiente.
            </span>
          </div>
        </div>
      )}

      <main className={styles.main}>
        <div className={styles.editorialIndexBar}>
          <div className={styles.indexLeft}>
            <span className={styles.indexMarker}>ED. 01</span>
            <span className={styles.indexMetaText}>BIBLIOTECA DE REFERÊNCIAS TÉCNICAS</span>
          </div>
          <span className={styles.indexRight}>PRIVADO POR PADRÃO · COMPARTILHAMENTO SOB DEMANDA</span>
        </div>

        <div className={styles.heroGrid}>
          <section className={styles.heroCopyColumn} aria-labelledby="landing-headline">
            <div className={styles.heroIntro}>
              <h2 id="landing-headline" className={styles.headline}>
                Seu arquivo pessoal de referências técnicas na web.
              </h2>
              <p className={styles.lead}>
                Salve documentações, artigos e guias de estudo com contexto, estruture tudo por
                coleções e tags e publique apenas os recortes que decidir compartilhar — mantendo
                suas notas pessoais sempre privadas.
              </p>

              {isAuthenticated ? (
                <div className={styles.ctaGroup}>
                  <Link to={ROUTES.LIBRARY} className={styles.ctaPrimaryLarge}>
                    <span>Acessar minha biblioteca</span>
                    <ArrowRightIcon size={17} />
                  </Link>
                  <Link to={ROUTES.COLLECTIONS} className={styles.ctaSecondaryLarge}>
                    <FolderIcon size={16} />
                    <span>Gerenciar coleções</span>
                  </Link>
                </div>
              ) : (
                <div className={styles.ctaGroup}>
                  <Link to={ROUTES.REGISTER} className={styles.ctaPrimaryLarge}>
                    <span>Começar agora</span>
                    <ArrowRightIcon size={17} />
                  </Link>
                  <Link to={ROUTES.LOGIN} className={styles.ctaSecondaryLarge}>
                    <KeyIcon size={16} />
                    <span>Entrar</span>
                  </Link>
                </div>
              )}
            </div>

            <section className={styles.demoBox} aria-labelledby="demo-box-title">
              <div className={styles.demoHeader}>
                <h3 id="demo-box-title" className={styles.demoTitle}>
                  Experimente sem cadastro
                </h3>
                <span className={styles.demoMeta}>ISOLADA · EXPIRA EM 24H</span>
              </div>
              <p className={styles.demoDescription}>
                Inicie uma conta temporária já populada com as coleções{' '}
                <strong>Backend &amp; APIs</strong>, <strong>Frontend &amp; UI</strong> e{' '}
                <strong>Banco de Dados &amp; Infra</strong> para testar busca por trigramas, filtros
                e organização em ambiente isolado.
              </p>

              <div className={styles.demoActions}>
                <Button
                  variant="secondary"
                  className={styles.demoButton}
                  isLoading={isStartingDemo}
                  loadingText="Preparando conta demo..."
                  disabled={isAuthLoading}
                  rightIcon={<ArrowRightIcon size={15} />}
                  onClick={() => {
                    void handleStartDemo();
                  }}
                >
                  Entrar como demo
                </Button>
                <Link to={publicPreviewPath} className={styles.inlineEditorialLink}>
                  <span>Ver exemplo público</span>
                  <ExternalLinkIcon size={14} />
                </Link>
              </div>

              {demoErrorMessage && (
                <div className={styles.demoError} role="alert">
                  <AlertCircleIcon size={16} className={styles.demoErrorIcon} />
                  <span>{demoErrorMessage}</span>
                </div>
              )}
            </section>
          </section>

          <aside className={styles.previewPanel} aria-labelledby="preview-panel-title">
            <div className={styles.previewTopStrip}>
              <span className={styles.previewEyebrow}>PRÉVIA DO COMPARTILHAMENTO PÚBLICO</span>
              <span className={styles.previewCount}>04 ITENS EM DESTAQUE</span>
            </div>

            <div className={styles.previewHeader}>
              <div className={styles.previewTitleBlock}>
                <h2 id="preview-panel-title" className={styles.previewTitle}>
                  Arquitetura &amp; Web Moderna
                </h2>
                <p className={styles.previewSubtitle}>
                  Ao publicar uma coleção, ela recebe um endereço dedicado somente para leitura. O
                  restante do seu catálogo permanece fechado.
                </p>
              </div>

              <div className={styles.collectionBadges}>
                <span className={styles.visibilityBadgePublic}>
                  <GlobeIcon size={13} />
                  <span>Pública</span>
                </span>
                <span className={styles.visibilityBadgePrivate}>
                  <LockIcon size={13} />
                  <span>Segurança &amp; Auth · Privada</span>
                </span>
              </div>
            </div>

            <ul className={styles.sampleList}>
              {SAMPLE_CURATION.map((item) => (
                <li key={item.code} className={styles.sampleItem}>
                  <div className={styles.sampleMetaRow}>
                    <span className={styles.sampleCode}>{item.code}</span>
                    <span className={styles.sampleDomain}>{item.domain}</span>
                    <span className={styles.sampleCollection}>{item.collection}</span>
                  </div>

                  <a
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={styles.sampleItemLink}
                  >
                    <span className={styles.sampleItemTitle}>{item.title}</span>
                    <ExternalLinkIcon size={14} className={styles.sampleExternalIcon} />
                  </a>

                  <p className={styles.sampleItemDescription}>{item.description}</p>

                  <div className={styles.sampleTags}>
                    {item.tags.map((tag) => (
                      <span key={tag} className={styles.sampleTag}>
                        #{tag}
                      </span>
                    ))}
                  </div>
                </li>
              ))}
            </ul>

            <p className={styles.privacyNote}>
              Notas pessoais privadas e coleções privadas nunca são incluídas nas respostas ou
              páginas públicas.
            </p>

            <div className={styles.previewFooter}>
              <span className={styles.slugReadout}>
                <TagIcon size={13} />
                <span>{publicPreviewPath}</span>
              </span>
              <Link to={publicPreviewPath} className={styles.dossierActionLink}>
                <span>Abrir coleção pública</span>
                <ArrowRightIcon size={15} />
              </Link>
            </div>
          </aside>
        </div>

        <div className={styles.halftoneDivider} aria-hidden="true" />

        <section className={styles.stepsSection} aria-labelledby="steps-heading">
          <div className={styles.stepsHeader}>
            <span className={styles.stepsKicker}>MÉTODO // ESTRUTURA DE ARQUIVO</span>
            <h2 id="steps-heading" className={styles.sectionHeading}>
              Fluxo editorial em três etapas
            </h2>
          </div>

          <div className={styles.stepsGrid}>
            <article className={styles.stepColumn}>
              <div className={styles.stepIndexRow}>
                <span className={styles.stepIndex}>01</span>
                <span className={styles.stepRuleLabel}>CAPTURA</span>
              </div>
              <h3 className={styles.stepTitle}>Salvar referências</h3>
              <p className={styles.stepText}>
                Guarde URLs verificadas com título claro, descrição contextual e notas pessoais
                restritas exclusivamente à sua sessão autenticada.
              </p>
            </article>

            <article className={styles.stepColumn}>
              <div className={styles.stepIndexRow}>
                <span className={styles.stepIndex}>02</span>
                <span className={styles.stepRuleLabel}>CATALOGAÇÃO</span>
              </div>
              <h3 className={styles.stepTitle}>Organizar com precisão</h3>
              <p className={styles.stepText}>
                Estruture por coleções temáticas e tags normalizadas, combinando pesquisa tolerante
                a variações, filtros combinados e ordenação determinística.
              </p>
            </article>

            <article className={styles.stepColumn}>
              <div className={styles.stepIndexRow}>
                <span className={styles.stepIndex}>03</span>
                <span className={styles.stepRuleLabel}>PUBLICAÇÃO</span>
              </div>
              <h3 className={styles.stepTitle}>Compartilhar sob demanda</h3>
              <p className={styles.stepText}>
                Gere uma URL pública somente para leitura para qualquer coleção selecionada e
                revogue o endereço imediatamente quando desejar encerrar o acesso.
              </p>
            </article>
          </div>
        </section>
      </main>

      <footer className={styles.footer}>
        <div className={styles.footerInner}>
          <span className={styles.footerBrand}>LINKVAULT — ARQUIVO DIGITAL DE REFERÊNCIAS</span>
          <span className={styles.footerMeta}>
            ISOLAMENTO POR CONTA · SESSÕES SERVER-SIDE · ACESSO PÚBLICO SOMENTE LEITURA
          </span>
        </div>
      </footer>
    </div>
  );
}