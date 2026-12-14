import {
  type ComponentStruct,
  type ComponentDef,
  type ComponentParams,
  type Component,
  type ComponentModel,
} from '@actdim/dynstruct/componentModel/contracts';
import { useComponent, toReact } from '@actdim/dynstruct/componentModel/react/hooks';
import { bind, bindProp } from '@actdim/dynstruct/componentModel/core';
import { useTabs, type TabItem, type TabsStruct } from '@actdim/dynstruct-mui/Tabs';
import type { AuthStatusResponse, FullDashboardData, RunSummarySchema } from './types';
import { DashboardAppMsgStruct, DashboardMsgChannels } from './bus';
import { DashboardApiService } from './services/apiService';
import { useHeader, type HeaderStruct } from './components/Header';
import { useOverviewView, type OverviewViewStruct } from './components/OverviewView';
import { useIssuesView, type IssuesViewStruct } from './components/IssuesKanbanView';
import { useGraphView, type GraphViewStruct } from './components/DAGGraphView';
import { useKBView, type KBViewStruct } from './components/KBExplorerView';
import { useSessionsView, type SessionsViewStruct } from './components/SessionsDecisionsView';
import { useEntityDrawer, type EntityDrawerStruct } from './components/EntityDrawer';
import { useSearchModal, type SearchModalStruct } from './components/SearchModal';
import { useActiveRunsPanel, type ActiveRunsPanelStruct } from './components/ActiveRunsPanel';
import { useLoginDialog, type LoginDialogStruct } from './components/LoginDialog';
import { useRunLauncherModal, type RunLauncherModalStruct } from './components/RunLauncherModal';

const BASE_TABS: TabItem[] = [
  { value: 'overview', label: 'Overview' },
  { value: 'issues', label: 'Issues & Kanban' },
  { value: 'graph', label: 'DAG Graph' },
  { value: 'kb', label: 'Knowledge Base' },
  { value: 'sessions', label: 'Sessions & ADR' },
];

export type DashboardAppStruct = ComponentStruct<
  DashboardAppMsgStruct,
  {
    props: {
      data: FullDashboardData | null;
      loading: boolean;
      error: string | null;
      activeTab: string;
      selectedEntityId: string | null;
      searchModalOpen: boolean;
      sseConnected: boolean;
      authStatus: AuthStatusResponse | null;
      loginDialogOpen: boolean;
      launchModalOpen: boolean;
      runs: RunSummarySchema[];
      runsLoading: boolean;
      pipelines: string[];
    };
    msgScope: {
      subscribe: DashboardMsgChannels<
        | 'APP.TAB.SET'
        | 'APP.ENTITY.SELECT'
        | 'APP.ENTITY.CLOSE'
        | 'APP.DATA.UPDATED'
        | 'APP.SSE.STATUS'
        | 'APP.SEARCH.OPEN'
        | 'APP.SEARCH.CLOSE'
        | 'APP.AUTH.REQUIRED'
        | 'APP.AUTH.OPEN'
        | 'APP.AUTH.LOGOUT'
        | 'APP.RUNS.REFRESH'
        | 'APP.RUN.LAUNCH.OPEN'
      >;
      publish: DashboardMsgChannels<
        | 'API.DASHBOARD.GETFULLDATA'
        | 'API.DASHBOARD.GETAUTHSTATUS'
        | 'API.DASHBOARD.LOGOUTAUTH'
        | 'API.DASHBOARD.LISTSUPERVISORRUNS'
        | 'API.DASHBOARD.LISTPIPELINETEMPLATES'
      >;
    };
    actions: {
      initialize: () => Promise<void>;
      loadData: () => Promise<void>;
      loadRuns: () => Promise<void>;
      loadPipelines: () => Promise<void>;
      handleAuthenticated: (status: AuthStatusResponse) => Promise<void>;
      logout: () => Promise<void>;
      selectEntity: (id: string) => void;
      closeEntity: () => void;
      switchTab: (tab: string) => void;
      openSearch: () => void;
      closeSearch: () => void;
    };
    children: {
      header: HeaderStruct;
      tabs: TabsStruct;
      overviewView: OverviewViewStruct;
      issuesView: IssuesViewStruct;
      graphView: GraphViewStruct;
      kbView: KBViewStruct;
      sessionsView: SessionsViewStruct;
      activeRunsPanel: ActiveRunsPanelStruct;
      entityDrawer: EntityDrawerStruct;
      searchModal: SearchModalStruct;
      loginDialog: LoginDialogStruct;
      runLauncherModal: RunLauncherModalStruct;
    };
  }
>;

export const useDashboardApp = (
  params?: ComponentParams<DashboardAppStruct>
): Component<DashboardAppStruct> => {
  let c: Component<DashboardAppStruct>;
  let m: ComponentModel<DashboardAppStruct>;

  const handleKeyDown = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
      e.preventDefault();
      m.openSearch();
    } else if (
      e.key === '/' &&
      e.target instanceof HTMLElement &&
      e.target.tagName !== 'INPUT' &&
      e.target.tagName !== 'TEXTAREA' &&
      e.target.tagName !== 'SELECT'
    ) {
      e.preventDefault();
      m.openSearch();
    }
  };

  const def: ComponentDef<DashboardAppStruct> = {
    regType: 'DashboardApp',
    props: {
      data: null,
      loading: true,
      error: null,
      activeTab: 'overview',
      selectedEntityId: null,
      searchModalOpen: false,
      sseConnected: false,
      authStatus: null,
      loginDialogOpen: false,
      launchModalOpen: false,
      runs: [],
      runsLoading: false,
      pipelines: [],
    },
    actions: {
      initialize: async () => {
        let authInfo: AuthStatusResponse | null = null;
        try {
          const authResp = await c.msgBus.request({
            channel: 'API.DASHBOARD.GETAUTHSTATUS',
            group: 'in',
            options: { timeout: 5000, abortSignal: new AbortController().signal },
          });
          authInfo = authResp.payload || null;
        } catch {
          // Offline test bus or standalone fallback without auth endpoint
          authInfo = null;
        }

        if (authInfo !== null) {
          m.authStatus = authInfo;
          DashboardApiService.setCsrfToken?.(authInfo.csrf_token ?? null);
          if (authInfo.service_mode && !authInfo.authenticated) {
            m.loading = false;
            m.loginDialogOpen = true;
            return;
          }
        }

        DashboardApiService.connectEvents?.();
        await m.loadData();
        if (authInfo?.service_mode && authInfo.authenticated) {
          await Promise.all([m.loadRuns(), m.loadPipelines()]);
        }
      },
      loadData: async () => {
        m.loading = true;
        try {
          const msgResp = await c.msgBus.request({
            channel: 'API.DASHBOARD.GETFULLDATA',
            group: 'in',
            options: {
              timeout: 10000,
              abortSignal: new AbortController().signal,
            },
          });
          m.data = msgResp.payload || null;
          m.error = null;
        } catch (err: unknown) {
          const message = err instanceof Error ? err.message : 'Error fetching data';
          console.error('Failed to load dashboard data:', err);
          m.error = message;
        } finally {
          m.loading = false;
        }
      },
      loadRuns: async () => {
        m.runsLoading = true;
        try {
          const resp = await c.msgBus.request({
            channel: 'API.DASHBOARD.LISTSUPERVISORRUNS',
            group: 'in',
            payload: [undefined, 100],
            options: { timeout: 10000, abortSignal: new AbortController().signal },
          });
          m.runs = resp.payload || [];
        } catch (err: unknown) {
          console.error('Failed to load supervisor runs:', err);
        } finally {
          m.runsLoading = false;
        }
      },
      loadPipelines: async () => {
        try {
          const resp = await c.msgBus.request({
            channel: 'API.DASHBOARD.LISTPIPELINETEMPLATES',
            group: 'in',
            options: { timeout: 10000, abortSignal: new AbortController().signal },
          });
          m.pipelines = resp.payload?.pipelines || [];
        } catch (err: unknown) {
          console.error('Failed to load pipelines:', err);
        }
      },
      handleAuthenticated: async (status: AuthStatusResponse) => {
        m.authStatus = status;
        DashboardApiService.setCsrfToken?.(status.csrf_token ?? null);
        m.loginDialogOpen = false;
        DashboardApiService.connectEvents?.();
        await m.loadData();
        if (status.service_mode && status.authenticated) {
          await Promise.all([m.loadRuns(), m.loadPipelines()]);
        }
      },
      logout: async () => {
        try {
          await c.msgBus.request({
            channel: 'API.DASHBOARD.LOGOUTAUTH',
            group: 'in',
            options: { timeout: 10000, abortSignal: new AbortController().signal },
          });
        } catch {
          // Proceed clearing local state even on network failure
        }
        DashboardApiService.stopEvents?.();
        DashboardApiService.setCsrfToken?.(null);
        m.data = null;
        m.runs = [];
        m.pipelines = [];
        if (m.authStatus) {
          m.authStatus = {
            ...m.authStatus,
            authenticated: false,
            user_id: undefined,
            operator_name: undefined,
            provider: undefined,
            csrf_token: undefined,
          };
        }
        m.loginDialogOpen = true;
      },
      selectEntity: (id: string) => {
        m.selectedEntityId = id;
      },
      closeEntity: () => {
        m.selectedEntityId = null;
      },
      switchTab: (tab: string) => {
        m.activeTab = tab;
      },
      openSearch: () => {
        m.searchModalOpen = true;
      },
      closeSearch: () => {
        m.searchModalOpen = false;
      },
    },
    msgBroker: {
      subscribe: {
        'APP.TAB.SET': {
          in: {
            callback: (msg) => {
              if (msg.payload) {
                m.switchTab(msg.payload);
              }
            },
          },
        },
        'APP.ENTITY.SELECT': {
          in: {
            callback: (msg) => {
              if (msg.payload?.id) {
                m.selectEntity(msg.payload.id);
              }
            },
          },
        },
        'APP.ENTITY.CLOSE': {
          in: {
            callback: () => {
              m.closeEntity();
            },
          },
        },
        'APP.DATA.UPDATED': {
          in: {
            callback: (msg) => {
              if (msg.payload) {
                m.data = msg.payload;
                m.error = null;
              }
            },
          },
        },
        'APP.SSE.STATUS': {
          in: {
            callback: (msg) => {
              m.sseConnected = Boolean(msg.payload?.connected);
            },
          },
        },
        'APP.SEARCH.OPEN': {
          in: {
            callback: () => {
              m.openSearch();
            },
          },
        },
        'APP.SEARCH.CLOSE': {
          in: {
            callback: () => {
              m.closeSearch();
            },
          },
        },
        'APP.AUTH.REQUIRED': {
          in: {
            callback: () => {
              DashboardApiService.stopEvents?.();
              DashboardApiService.setCsrfToken?.(null);
              if (m.authStatus) {
                m.authStatus = {
                  ...m.authStatus,
                  authenticated: false,
                  csrf_token: undefined,
                };
              }
              m.loginDialogOpen = true;
            },
          },
        },
        'APP.AUTH.OPEN': {
          in: {
            callback: () => {
              m.loginDialogOpen = true;
            },
          },
        },
        'APP.AUTH.LOGOUT': {
          in: {
            callback: () => {
              void m.logout();
            },
          },
        },
        'APP.RUNS.REFRESH': {
          in: {
            callback: () => {
              if (m.authStatus?.service_mode && m.authStatus.authenticated) {
                void m.loadRuns();
              }
            },
          },
        },
        'APP.RUN.LAUNCH.OPEN': {
          in: {
            callback: () => {
              if (m.authStatus?.service_mode) {
                m.launchModalOpen = true;
              }
            },
          },
        },
      },
    },
    events: {
      onReady: async () => {
        DashboardApiService.start({ deferSse: true });
        window.addEventListener('keydown', handleKeyDown);
        await m.initialize();
      },
      onDestroy: () => {
        window.removeEventListener('keydown', handleKeyDown);
        DashboardApiService.stop();
      },
    },
    children: {
      header: useHeader({
        repoName: bind(() => m.data?.repo_name || 'Along'),
        scanTimestamp: bind(() => m.data?.metrics.scan_timestamp || ''),
        sseConnected: bind(() => m.sseConnected),
        protocolVersion: bind(() => m.data?.metrics.protocol_version || '3.9.4'),
        serviceMode: bind(() => Boolean(m.authStatus?.service_mode)),
        authenticated: bind(() => Boolean(m.authStatus?.authenticated)),
        operatorName: bind(() => m.authStatus?.operator_name || ''),
      }),
      tabs: useTabs({
        value: bind(() => m.activeTab),
        onChange: (v: string) => {
          m.switchTab(v);
        },
        variant: 'scrollable',
        tabs: bind(() =>
          m.authStatus?.service_mode
            ? [...BASE_TABS, { value: 'runs', label: 'Runs' }]
            : BASE_TABS,
        ),
        sx: {
          minHeight: '44px',
          '& .MuiTab-root': {
            color: '#94a3b8',
            fontSize: '0.8125rem',
            fontWeight: 600,
            textTransform: 'none',
            minHeight: '44px',
            padding: '8px 16px',
            borderRadius: '8px',
            transition: 'all 0.2s',
            '&.Mui-selected': {
              color: '#38bdf8',
              backgroundColor: 'rgba(56, 189, 248, 0.1)',
            },
          },
          '& .MuiTabs-indicator': {
            backgroundColor: '#38bdf8',
            height: '3px',
            borderRadius: '3px',
          },
        },
      }),
      overviewView: useOverviewView({
        data: bind(() => m.data),
      }),
      issuesView: useIssuesView({
        issues: bind(() => m.data?.issues || []),
      }),
      graphView: useGraphView({
        graphData: bind(() => m.data?.graph || { nodes: [], edges: [] }),
      }),
      kbView: useKBView({
        articles: bind(() => m.data?.kb_articles || []),
      }),
      sessionsView: useSessionsView({
        sessions: bind(() => m.data?.sessions || []),
        decisions: bind(() => m.data?.decisions || []),
      }),
      activeRunsPanel: useActiveRunsPanel({
        runs: bindProp(() => m, 'runs'),
        loading: bindProp(() => m, 'runsLoading'),
        onOpenLaunchModal: () => {
          m.launchModalOpen = true;
        },
        onRunsChanged: async () => {
          await m.loadRuns();
        },
      }),
      entityDrawer: useEntityDrawer({
        data: bind(() => m.data),
        selectedEntityId: bindProp(() => m, 'selectedEntityId'),
      }),
      searchModal: useSearchModal({
        isOpen: bind(
          () => m.searchModalOpen,
          (open) => {
            m.searchModalOpen = open;
          }
        ),
        data: bind(() => m.data),
      }),
      loginDialog: useLoginDialog({
        isOpen: bindProp(() => m, 'loginDialogOpen'),
        authStatus: bindProp(() => m, 'authStatus'),
        onAuthenticated: (status: AuthStatusResponse) => {
          void m.handleAuthenticated(status);
        },
        onClose: () => {
          m.loginDialogOpen = false;
        },
      }),
      runLauncherModal: useRunLauncherModal({
        isOpen: bindProp(() => m, 'launchModalOpen'),
        issues: bind(() => m.data?.issues || []),
        pipelines: bindProp(() => m, 'pipelines'),
        defaultRuntime: bind(() => m.authStatus?.default_runtime),
        onLaunched: (run: RunSummarySchema) => {
          m.runs = [run, ...m.runs.filter((r) => r.run_id !== run.run_id)];
          m.activeTab = 'runs';
          void m.loadRuns();
        },
        onClose: () => {
          m.launchModalOpen = false;
        },
      }),
    },
    view: () => {
      if (m.loading && !m.data && !m.loginDialogOpen) {
        return (
          <div className="min-h-screen bg-slate-950 flex flex-col items-center justify-center text-slate-400 space-y-4">
            <span className="iconify lucide--loader-2 w-8 h-8 text-sky-400 animate-spin" />
            <p className="text-sm font-mono">Loading Along Dashboard &amp; KB Engine via MsgMesh...</p>
          </div>
        );
      }

      if (m.error && !m.data && !m.loginDialogOpen) {
        return (
          <div className="min-h-screen bg-slate-950 flex flex-col items-center justify-center text-slate-300 p-6">
            <div className="bg-slate-900 border border-rose-800/80 rounded-2xl p-6 max-w-md w-full text-center space-y-4 shadow-xl">
              <span className="iconify lucide--alert-triangle w-10 h-10 text-rose-400 mx-auto" />
              <h2 className="text-lg font-bold text-slate-100">Failed to Connect to Dashboard API</h2>
              <p className="text-xs text-slate-400 font-mono">{m.error}</p>
              <button
                type="button"
                onClick={() => {
                  void m.loadData();
                }}
                className="px-4 py-2 bg-sky-600 hover:bg-sky-500 rounded-xl text-xs font-semibold text-white transition cursor-pointer"
              >
                Retry Connection
              </button>
            </div>
          </div>
        );
      }

      return (
        <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col selection:bg-sky-500/30 selection:text-sky-200">
          {/* Header */}
          <c.children.Header />

          {/* Subheader Navigation with Material UI Tabs */}
          <div className="bg-slate-900/90 border-b border-slate-800">
            <div className="w-full px-4 sm:px-6 lg:px-8">
              <c.children.Tabs />
            </div>
          </div>

          {/* Main View Area */}
          <main className="flex-1 w-full px-4 sm:px-6 lg:px-8 py-6">
            {m.data ? (
              <>
                {m.activeTab === 'overview' && <c.children.OverviewView />}
                {m.activeTab === 'issues' && <c.children.IssuesView />}
                {m.activeTab === 'graph' && <c.children.GraphView />}
                {m.activeTab === 'kb' && <c.children.KbView />}
                {m.activeTab === 'sessions' && <c.children.SessionsView />}
                {m.activeTab === 'runs' && <c.children.ActiveRunsPanel />}
              </>
            ) : (
              m.authStatus?.service_mode && !m.authStatus.authenticated && (
                <div className="flex flex-col items-center justify-center py-20 text-center space-y-4">
                  <span className="iconify lucide--lock w-10 h-10 text-amber-400" />
                  <h2 className="text-lg font-bold text-slate-100">Dashboard Session Locked</h2>
                  <p className="text-sm text-slate-400 max-w-md">
                    Authenticate with an allowlisted Telegram operator to access runs, repository entities, and live SSE logs.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      m.loginDialogOpen = true;
                    }}
                    className="px-4 py-2 bg-sky-600 hover:bg-sky-500 rounded-xl text-xs font-semibold text-white cursor-pointer"
                  >
                    Open Operator Sign In
                  </button>
                </div>
              )
            )}
          </main>

          {/* Drawers and Modals */}
          <c.children.EntityDrawer />
          <c.children.SearchModal />
          <c.children.LoginDialog />
          <c.children.RunLauncherModal />
        </div>
      );
    },
  };

  c = useComponent(def, params ?? {});
  m = c.model;
  return c;
};

export const App = toReact(useDashboardApp);
