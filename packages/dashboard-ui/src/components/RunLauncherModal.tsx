import {
  type ComponentStruct,
  type ComponentDef,
  type ComponentParams,
  type Component,
  type ComponentModel,
} from '@actdim/dynstruct/componentModel/contracts';
import { useComponent, toReact } from '@actdim/dynstruct/componentModel/react/hooks';
import { bindProp, prop } from '@actdim/dynstruct/componentModel/core';
import { useDialog, type DialogStruct } from '@actdim/dynstruct-mui/Dialog';
import { tw } from '@actdim/ui-core/theme';
import type { CreateRunRequest, Issue, RunSummarySchema } from '../types';
import { DashboardAppMsgStruct, DashboardMsgChannels } from '../bus';
import { extractApiErrorMessage } from '../services/apiService';

export type RunLauncherBodyStruct = ComponentStruct<
  DashboardAppMsgStruct,
  {
    props: {
      kind: 'issue' | 'pipeline';
      selectedSlug: string;
      selectedPipeline: string;
      defaultRuntime: string | undefined;
      runtime: string;
      model: string;
      effort: string;
      worktree: boolean;
      dryRun: boolean;
      issues: Issue[];
      pipelines: string[];
      submitting: boolean;
      error: string | null;
      onKindChange: (val: 'issue' | 'pipeline') => void;
      onSlugChange: (val: string) => void;
      onPipelineChange: (val: string) => void;
      onRuntimeChange: (val: string) => void;
      onModelChange: (val: string) => void;
      onEffortChange: (val: string) => void;
      onWorktreeChange: (val: boolean) => void;
      onDryRunChange: (val: boolean) => void;
      onSubmit: () => void;
      onClose: () => void;
    };
  }
>;

export const useRunLauncherBody = (
  params: ComponentParams<RunLauncherBodyStruct>,
): Component<RunLauncherBodyStruct> => {
  let m: ComponentModel<RunLauncherBodyStruct>;

  const def: ComponentDef<RunLauncherBodyStruct> = {
    regType: 'RunLauncherBody',
    props: {
      kind: 'issue',
      selectedSlug: '',
      selectedPipeline: '',
      defaultRuntime: undefined,
      runtime: '',
      model: '',
      effort: '',
      worktree: true,
      dryRun: false,
      issues: [],
      pipelines: [],
      submitting: false,
      error: null,
      onKindChange: prop<(val: 'issue' | 'pipeline') => void>({ initialValue: () => {}, reactive: false }),
      onSlugChange: prop<(val: string) => void>({ initialValue: () => {}, reactive: false }),
      onPipelineChange: prop<(val: string) => void>({ initialValue: () => {}, reactive: false }),
      onRuntimeChange: prop<(val: string) => void>({ initialValue: () => {}, reactive: false }),
      onModelChange: prop<(val: string) => void>({ initialValue: () => {}, reactive: false }),
      onEffortChange: prop<(val: string) => void>({ initialValue: () => {}, reactive: false }),
      onWorktreeChange: prop<(val: boolean) => void>({ initialValue: () => {}, reactive: false }),
      onDryRunChange: prop<(val: boolean) => void>({ initialValue: () => {}, reactive: false }),
      onSubmit: prop<() => void>({ initialValue: () => {}, reactive: false }),
      onClose: prop<() => void>({ initialValue: () => {}, reactive: false }),
    },
    view: () => {
      const openIssues = m.issues.filter(
        (iss) => iss.status !== 'done' && iss.status !== 'cancelled' && iss.status !== 'superseded',
      );
      const effectiveSlug = m.selectedSlug || openIssues[0]?.slug || m.issues[0]?.slug || '';
      const effectivePipeline = m.selectedPipeline || m.pipelines[0] || '';

      return (
        <div className={tw('bg-surface-panel text-fg-default p-relaxed space-y-normal')}>
          <div className={tw('flex items-center justify-between border-b border-line-default pb-normal')}>
            <div className={tw('flex items-center gap-snug')}>
              <span className={`iconify lucide--play-circle text-sky-400 ${tw('size-icon-md')}`} />
              <div>
                <h2 className={tw('text-body font-emphasis text-fg-default')}>Launch Orchestrator Run</h2>
                <p className={tw('text-caption text-fg-muted')}>
                  Dispatch an isolated background worker subprocess supervised by the daemon.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                m.onClose();
              }}
              className={tw('text-fg-muted hover:text-fg-default p-tight rounded-control cursor-pointer')}
              title="Close modal"
            >
              <span className={`iconify lucide--x ${tw('size-icon-sm')}`} />
            </button>
          </div>

          <div className={tw('flex gap-tight')}>
            <button
              type="button"
              onClick={() => {
                m.onKindChange('issue');
              }}
              className={`flex-1 py-2 px-3 rounded-lg border text-xs font-semibold cursor-pointer transition ${
                m.kind === 'issue'
                  ? 'bg-sky-500/20 border-sky-500/60 text-sky-300'
                  : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              Issue Execution
            </button>
            <button
              type="button"
              onClick={() => {
                m.onKindChange('pipeline');
              }}
              className={`flex-1 py-2 px-3 rounded-lg border text-xs font-semibold cursor-pointer transition ${
                m.kind === 'pipeline'
                  ? 'bg-sky-500/20 border-sky-500/60 text-sky-300'
                  : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              Stages Pipeline Template
            </button>
          </div>

          {m.kind === 'issue' ? (
            <div className={tw('space-y-tight')}>
              <label className={tw('block text-caption font-emphasis text-fg-muted')}>
                Target Issue
              </label>
              <select
                value={effectiveSlug}
                onChange={(e) => {
                  m.onSlugChange(e.currentTarget.value);
                }}
                className={`${tw('w-full rounded-control border border-line-default px-normal py-snug text-caption text-fg-default focus:outline-none')} bg-slate-950`}
              >
                {m.issues.map((iss) => (
                  <option key={iss.id} value={iss.slug}>
                    {iss.id} [{iss.status}] {iss.title ? `- ${iss.title}` : ''}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div className={tw('space-y-normal')}>
              <div className={tw('space-y-tight')}>
                <label className={tw('block text-caption font-emphasis text-fg-muted')}>
                  Pipeline Template
                </label>
                <select
                  value={effectivePipeline}
                  onChange={(e) => {
                    m.onPipelineChange(e.currentTarget.value);
                  }}
                  className={`${tw('w-full rounded-control border border-line-default px-normal py-snug text-caption text-fg-default focus:outline-none')} bg-slate-950`}
                >
                  {m.pipelines.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </div>

              <div className={tw('space-y-tight')}>
                <label className={tw('block text-caption font-emphasis text-fg-muted')}>
                  Optional Issue Binding
                </label>
                <select
                  value={m.selectedSlug}
                  onChange={(e) => {
                    m.onSlugChange(e.currentTarget.value);
                  }}
                  className={`${tw('w-full rounded-control border border-line-default px-normal py-snug text-caption text-fg-default focus:outline-none')} bg-slate-950`}
                >
                  <option value="">(Ad-hoc ephemeral worktree - no bound issue)</option>
                  {m.issues.map((iss) => (
                    <option key={iss.id} value={iss.slug}>
                      {iss.id} [{iss.status}]
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          <div className={tw('grid grid-cols-1 sm:grid-cols-3 gap-normal')}>
            <div className={tw('space-y-tight')}>
              <label className={tw('block text-micro font-code text-fg-muted')}>Runtime Override</label>
              <select
                value={m.runtime}
                onChange={(e) => {
                  m.onRuntimeChange(e.currentTarget.value);
                }}
                className={`${tw('w-full rounded-control border border-line-default px-snug py-snug text-caption text-fg-default')} bg-slate-950`}
              >
                <option value="">Default ({m.defaultRuntime || 'unset'})</option>
                <option value="claude-code">claude-code</option>
                <option value="codex">codex</option>
                <option value="opencode">opencode</option>
              </select>
            </div>
            <div className={tw('space-y-tight')}>
              <label className={tw('block text-micro font-code text-fg-muted')}>Model Override</label>
              <input
                type="text"
                value={m.model}
                placeholder="e.g. opus, gpt-5"
                onChange={(e) => {
                  m.onModelChange(e.currentTarget.value);
                }}
                className={`${tw('w-full rounded-control border border-line-default px-snug py-snug text-caption text-fg-default')} bg-slate-950`}
              />
            </div>
            <div className={tw('space-y-tight')}>
              <label className={tw('block text-micro font-code text-fg-muted')}>Effort Override</label>
              <input
                type="text"
                value={m.effort}
                placeholder="e.g. high"
                onChange={(e) => {
                  m.onEffortChange(e.currentTarget.value);
                }}
                className={`${tw('w-full rounded-control border border-line-default px-snug py-snug text-caption text-fg-default')} bg-slate-950`}
              />
            </div>
          </div>

          <div className={tw('flex flex-wrap items-center gap-relaxed')}>
            <label className={tw('flex items-center gap-tight text-caption text-fg-default cursor-pointer')}>
              <input
                type="checkbox"
                checked={m.worktree}
                onChange={(e) => {
                  m.onWorktreeChange(e.currentTarget.checked);
                }}
              />
              <span>Isolate in git worktree</span>
            </label>
            <label className={tw('flex items-center gap-tight text-caption text-fg-default cursor-pointer')}>
              <input
                type="checkbox"
                checked={m.dryRun}
                onChange={(e) => {
                  m.onDryRunChange(e.currentTarget.checked);
                }}
              />
              <span>Dry-run preview only</span>
            </label>
          </div>

          {m.error && (
            <div className={`${tw('rounded-panel p-normal text-caption')} border border-rose-700/60 bg-rose-950/40 text-rose-200`}>
              {m.error}
            </div>
          )}

          <div className={tw('flex items-center justify-end gap-snug border-t border-line-default pt-normal')}>
            <button
              type="button"
              onClick={() => {
                m.onClose();
              }}
              className={`${tw('px-normal py-snug rounded-control text-caption font-emphasis cursor-pointer')} bg-slate-800 hover:bg-slate-700 text-slate-200`}
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={m.submitting}
              onClick={() => {
                m.onSubmit();
              }}
              className={`${tw('px-normal py-snug rounded-control text-caption font-emphasis cursor-pointer flex items-center gap-tight')} bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white`}
            >
              <span className={`iconify ${m.submitting ? 'lucide--loader-2 animate-spin' : 'lucide--rocket'} ${tw('size-icon-sm')}`} />
              <span>{m.submitting ? 'Dispatching...' : 'Enqueue Run'}</span>
            </button>
          </div>
        </div>
      );
    },
  };

  const c = useComponent(def, params);
  m = c.model;
  return c;
};

export type RunLauncherModalStruct = ComponentStruct<
  DashboardAppMsgStruct,
  {
    props: {
      isOpen: boolean;
      issues: Issue[];
      pipelines: string[];
      onLaunched: (run: RunSummarySchema) => void;
      onClose: () => void;
      kind: 'issue' | 'pipeline';
      selectedSlug: string;
      selectedPipeline: string;
      defaultRuntime: string | undefined;
      runtime: string;
      model: string;
      effort: string;
      worktree: boolean;
      dryRun: boolean;
      submitting: boolean;
      error: string | null;
    };
    msgScope: {
      subscribe: DashboardMsgChannels<'APP.RUN.LAUNCH.OPEN'>;
      publish: DashboardMsgChannels<'API.DASHBOARD.CREATESUPERVISORRUN'>;
    };
    actions: {
      submit: () => Promise<void>;
      close: () => void;
    };
    children: {
      body: RunLauncherBodyStruct;
      dialog: DialogStruct;
    };
  }
>;

export const useRunLauncherModal = (
  params?: ComponentParams<RunLauncherModalStruct>,
): Component<RunLauncherModalStruct> => {
  let c: Component<RunLauncherModalStruct>;
  let m: ComponentModel<RunLauncherModalStruct>;

  const def: ComponentDef<RunLauncherModalStruct> = {
    regType: 'RunLauncherModal',
    props: {
      isOpen: false,
      issues: [],
      pipelines: [],
      onLaunched: prop<(run: RunSummarySchema) => void>({ initialValue: () => {}, reactive: false }),
      onClose: prop<() => void>({ initialValue: () => {}, reactive: false }),
      kind: 'issue',
      selectedSlug: '',
      selectedPipeline: '',
      defaultRuntime: undefined,
      runtime: '',
      model: '',
      effort: '',
      worktree: true,
      dryRun: false,
      submitting: false,
      error: null,
    },
    actions: {
      submit: async () => {
        m.submitting = true;
        m.error = null;
        try {
          const openIssues = m.issues.filter(
            (iss) => iss.status !== 'done' && iss.status !== 'cancelled' && iss.status !== 'superseded',
          );
          const resolvedSlug =
            m.kind === 'issue'
              ? m.selectedSlug || openIssues[0]?.slug || m.issues[0]?.slug || undefined
              : m.selectedSlug || undefined;
          const resolvedPipeline =
            m.kind === 'pipeline'
              ? m.selectedPipeline || m.pipelines[0] || undefined
              : undefined;

          const body: CreateRunRequest = {
            kind: m.kind,
            slug: resolvedSlug,
            pipeline: resolvedPipeline,
            runtime: m.runtime.trim() || undefined,
            model: m.model.trim() || undefined,
            effort: m.effort.trim() || undefined,
            timeout: undefined,
            worktree: m.worktree,
            dry_run: m.dryRun,
            from_stage: undefined,
            set_vars: {},
            chat_id: undefined,
          };

          const resp = await c.msgBus.request({
            channel: 'API.DASHBOARD.CREATESUPERVISORRUN',
            group: 'in',
            payload: [body],
            options: { timeout: 15000, abortSignal: new AbortController().signal },
          });
          if (resp.payload) {
            m.onLaunched(resp.payload);
          }
          m.onClose();
        } catch (err: unknown) {
          m.error = extractApiErrorMessage(err, 'Failed to enqueue run');
        } finally {
          m.submitting = false;
        }
      },
      close: () => {
        m.error = null;
        m.onClose();
      },
    },
    msgBroker: {
      subscribe: {
        'APP.RUN.LAUNCH.OPEN': {
          in: {
            callback: (msg) => {
              m.error = null;
              if (msg.payload?.kind) {
                m.kind = msg.payload.kind;
              }
              if (msg.payload?.slug !== undefined) {
                m.selectedSlug = msg.payload.slug;
              }
            },
          },
        },
      },
    },
    children: {
      body: useRunLauncherBody({
        kind: bindProp(() => m, 'kind'),
        selectedSlug: bindProp(() => m, 'selectedSlug'),
        selectedPipeline: bindProp(() => m, 'selectedPipeline'),
        defaultRuntime: bindProp(() => m, 'defaultRuntime'),
        runtime: bindProp(() => m, 'runtime'),
        model: bindProp(() => m, 'model'),
        effort: bindProp(() => m, 'effort'),
        worktree: bindProp(() => m, 'worktree'),
        dryRun: bindProp(() => m, 'dryRun'),
        issues: bindProp(() => m, 'issues'),
        pipelines: bindProp(() => m, 'pipelines'),
        submitting: bindProp(() => m, 'submitting'),
        error: bindProp(() => m, 'error'),
        onKindChange: (val: 'issue' | 'pipeline') => {
          m.kind = val;
        },
        onSlugChange: (val: string) => {
          m.selectedSlug = val;
        },
        onPipelineChange: (val: string) => {
          m.selectedPipeline = val;
        },
        onRuntimeChange: (val: string) => {
          m.runtime = val;
        },
        onModelChange: (val: string) => {
          m.model = val;
        },
        onEffortChange: (val: string) => {
          m.effort = val;
        },
        onWorktreeChange: (val: boolean) => {
          m.worktree = val;
        },
        onDryRunChange: (val: boolean) => {
          m.dryRun = val;
        },
        onSubmit: () => {
          void m.submit();
        },
        onClose: () => {
          m.close();
        },
      }),
      dialog: useDialog({
        open: bindProp(() => m, 'isOpen'),
        onClose: () => {
          m.close();
        },
        maxWidth: 'sm',
        fullWidth: true,
        sx: {
          zIndex: 1450,
          '& .MuiDialog-paper': {
            backgroundColor: 'var(--color-surface-panel)',
            color: 'var(--color-fg-default)',
            backgroundImage: 'none',
            borderRadius: '16px',
            border: '1px solid var(--color-line-default)',
            overflow: 'hidden',
            margin: '16px',
          },
          '& .MuiBackdrop-root': {
            backgroundColor: 'var(--color-surface-scrim)',
            backdropFilter: 'blur(4px)',
          },
        },
        content: () => <c.children.Body />,
      }),
    },
    view: () => <c.children.Dialog />,
  };

  c = useComponent(def, params ?? {});
  m = c.model;
  return c;
};

export const RunLauncherModal = toReact(useRunLauncherModal);
