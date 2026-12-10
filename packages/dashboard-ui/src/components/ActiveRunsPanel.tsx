import {
  type ComponentStruct,
  type ComponentDef,
  type ComponentParams,
  type Component,
  type ComponentModel,
} from '@actdim/dynstruct/componentModel/contracts';
import { useComponent, toReact } from '@actdim/dynstruct/componentModel/react/hooks';
import { prop } from '@actdim/dynstruct/componentModel/core';
import { tw } from '@actdim/ui-core/theme';
import type {
  ResumeRunRequest,
  RunStageEventPayload,
  RunStatusEventPayload,
  RunSummarySchema,
} from '../types';
import { DashboardAppMsgStruct, DashboardMsgChannels } from '../bus';
import { extractApiErrorMessage } from '../services/apiService';
import { isNewEvent, nextBackoffMs, parseEventId } from '../services/sseReconnect';

function statusBadgeClasses(status: string): string {
  switch (status) {
    case 'running':
      return 'bg-sky-950/80 text-sky-300 border-sky-700/70';
    case 'queued':
      return 'bg-slate-800 text-slate-300 border-slate-700';
    case 'needs-input':
      return 'bg-amber-950/80 text-amber-300 border-amber-700/70';
    case 'completed':
    case 'passed':
    case 'dry-run':
      return 'bg-emerald-950/80 text-emerald-300 border-emerald-700/70';
    case 'cancelled':
    case 'skipped':
      return 'bg-slate-900 text-slate-400 border-slate-700';
    default:
      return 'bg-rose-950/80 text-rose-300 border-rose-700/70';
  }
}

export type ActiveRunsPanelStruct = ComponentStruct<
  DashboardAppMsgStruct,
  {
    props: {
      runs: RunSummarySchema[];
      loading: boolean;
      onOpenLaunchModal: () => void;
      onRunsChanged: () => Promise<void>;
      selectedRunId: string | null;
      liveEvents: RunStageEventPayload[];
      liveRunOverride: RunStatusEventPayload | null;
      resumeAnswer: string;
      resumeFromStage: string;
      actionPending: boolean;
      actionError: string | null;
      sseActiveRunId: string | null;
    };
    msgScope: {
      publish: DashboardMsgChannels<
        | 'API.DASHBOARD.STOPSUPERVISORRUN'
        | 'API.DASHBOARD.RESUMESUPERVISORRUN'
      >;
    };
    actions: {
      selectRun: (runId: string) => void;
      stopRun: (runId: string) => Promise<void>;
      resumeRun: (run: RunSummarySchema) => Promise<void>;
      disconnectSse: () => void;
    };
  }
>;

export const useActiveRunsPanel = (
  params?: ComponentParams<ActiveRunsPanelStruct>,
): Component<ActiveRunsPanelStruct> => {
  let c: Component<ActiveRunsPanelStruct>;
  let m: ComponentModel<ActiveRunsPanelStruct>;
  let runSse: EventSource | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let reconnectAttempt = 0;
  let lastSeenEventId: number | null = null;

  const clearReconnectTimer = () => {
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  };

  const closeRunSse = () => {
    clearReconnectTimer();
    if (runSse) {
      runSse.close();
      runSse = null;
    }
    m.sseActiveRunId = null;
  };

  const openRunSse = (runId: string) => {
    closeRunSse();
    m.liveEvents = [];
    m.liveRunOverride = null;
    reconnectAttempt = 0;
    lastSeenEventId = null;
    connectRunSse(runId);
  };

  const connectRunSse = (runId: string) => {
    try {
      const source = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`);
      runSse = source;
      m.sseActiveRunId = runId;

      source.onopen = () => {
        reconnectAttempt = 0;
      };

      source.addEventListener('stage_event', (ev: Event) => {
        if (!(ev instanceof MessageEvent) || typeof ev.data !== 'string') {
          return;
        }
        // A manual reconnect replays from the start: drop already-seen ids.
        const eventId = parseEventId(ev.lastEventId);
        if (!isNewEvent(eventId, lastSeenEventId)) {
          return;
        }
        try {
          const parsed: RunStageEventPayload = JSON.parse(ev.data);
          if (eventId !== null) {
            lastSeenEventId = eventId;
          }
          m.liveEvents = [...m.liveEvents.slice(-199), parsed];
        } catch {
          // Ignore malformed SSE line
        }
      });

      source.addEventListener('run_status', (ev: Event) => {
        if (!(ev instanceof MessageEvent) || typeof ev.data !== 'string') {
          return;
        }
        try {
          const parsed: RunStatusEventPayload = JSON.parse(ev.data);
          m.liveRunOverride = parsed;
          void m.onRunsChanged();
          const st = parsed.status ?? '';
          if (
            st === 'completed' ||
            st === 'failed' ||
            st === 'cancelled' ||
            st === 'interrupted' ||
            st === 'timeout' ||
            st === 'blocked' ||
            st === 'dry-run' ||
            st === 'needs-input'
          ) {
            closeRunSse();
          }
        } catch {
          // Ignore malformed status event
        }
      });

      source.onerror = () => {
        if (runSse !== source) {
          return;
        }
        // CONNECTING: the browser retries on its own and sends Last-Event-ID.
        // CLOSED: the connection was refused (e.g. HTTP error); retry with backoff.
        if (source.readyState === EventSource.CLOSED) {
          scheduleReconnect(runId, source);
        }
      };
    } catch {
      scheduleReconnect(runId, null);
    }
  };

  const scheduleReconnect = (runId: string, source: EventSource | null) => {
    if (source) {
      source.close();
    }
    runSse = null;
    clearReconnectTimer();
    const delay = nextBackoffMs(reconnectAttempt);
    reconnectAttempt += 1;
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      connectRunSse(runId);
    }, delay);
  };

  const def: ComponentDef<ActiveRunsPanelStruct> = {
    regType: 'ActiveRunsPanel',
    props: {
      runs: [],
      loading: false,
      onOpenLaunchModal: prop<() => void>({ initialValue: () => {}, reactive: false }),
      onRunsChanged: prop<() => Promise<void>>({ initialValue: async () => {}, reactive: false }),
      selectedRunId: null,
      liveEvents: [],
      liveRunOverride: null,
      resumeAnswer: '',
      resumeFromStage: '',
      actionPending: false,
      actionError: null,
      sseActiveRunId: null,
    },
    actions: {
      selectRun: (runId: string) => {
        m.selectedRunId = runId;
        m.actionError = null;
        openRunSse(runId);
      },
      stopRun: async (runId: string) => {
        m.actionPending = true;
        m.actionError = null;
        try {
          await c.msgBus.request({
            channel: 'API.DASHBOARD.STOPSUPERVISORRUN',
            group: 'in',
            payload: [runId],
            options: { timeout: 15000, abortSignal: new AbortController().signal },
          });
          await m.onRunsChanged();
        } catch (err: unknown) {
          m.actionError = extractApiErrorMessage(err, 'Failed to stop run');
        } finally {
          m.actionPending = false;
        }
      },
      resumeRun: async (run: RunSummarySchema) => {
        m.actionPending = true;
        m.actionError = null;
        try {
          const trimmedAnswer = m.resumeAnswer.trim();
          const reqBody: ResumeRunRequest = {
            from_stage: m.resumeFromStage.trim() || undefined,
            answer: trimmedAnswer || undefined,
            set_vars: trimmedAnswer ? { human_input: trimmedAnswer } : {},
          };
          await c.msgBus.request({
            channel: 'API.DASHBOARD.RESUMESUPERVISORRUN',
            group: 'in',
            payload: [run.run_id, reqBody],
            options: { timeout: 15000, abortSignal: new AbortController().signal },
          });
          m.resumeAnswer = '';
          m.resumeFromStage = '';
          openRunSse(run.run_id);
          await m.onRunsChanged();
        } catch (err: unknown) {
          m.actionError = extractApiErrorMessage(err, 'Failed to resume run');
        } finally {
          m.actionPending = false;
        }
      },
      disconnectSse: () => {
        closeRunSse();
      },
    },
    events: {
      onDestroy: () => {
        closeRunSse();
      },
    },
    view: () => {
      const activeId = m.selectedRunId || m.runs[0]?.run_id || null;
      const selectedRun = m.runs.find((r) => r.run_id === activeId) ?? null;
      const stages =
        selectedRun && m.liveRunOverride?.run_id === selectedRun.run_id && m.liveRunOverride.stages
          ? m.liveRunOverride.stages
          : selectedRun?.stages ?? [];
      const effectiveStatus =
        selectedRun && m.liveRunOverride?.run_id === selectedRun.run_id && m.liveRunOverride.status
          ? m.liveRunOverride.status
          : selectedRun?.status ?? '';

      const canStop = effectiveStatus === 'queued' || effectiveStatus === 'running';
      const canResume =
        effectiveStatus === 'needs-input' ||
        effectiveStatus === 'interrupted' ||
        effectiveStatus === 'failed';

      return (
        <div className={tw('space-y-normal')}>
          <div className={tw('flex flex-wrap items-center justify-between gap-normal')}>
            <div>
              <h2 className="text-lg font-bold text-slate-100">
                Active &amp; Historical Runs
              </h2>
              <p className={tw('text-caption text-fg-muted')}>
                Supervise isolated worker subprocesses, live stage telemetry, and pause/resume interventions.
              </p>
            </div>
            <div className={tw('flex items-center gap-tight')}>
              <button
                type="button"
                onClick={() => {
                  void m.onRunsChanged();
                }}
                className={`${tw('px-normal py-snug rounded-control text-caption cursor-pointer flex items-center gap-tight')} bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300`}
              >
                <span className={`iconify lucide--refresh-cw w-3.5 h-3.5 ${m.loading ? 'animate-spin' : ''}`} />
                <span>Refresh</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  m.onOpenLaunchModal();
                }}
                className={`${tw('px-normal py-snug rounded-control text-caption font-emphasis cursor-pointer flex items-center gap-tight')} bg-sky-600 hover:bg-sky-500 text-white`}
              >
                <span className="iconify lucide--plus w-3.5 h-3.5" />
                <span>Launch Run</span>
              </button>
            </div>
          </div>

          <div className={tw('grid grid-cols-1 lg:grid-cols-12 gap-normal')}>
            {/* Runs Queue & History */}
            <div className={tw('lg:col-span-5 space-y-tight')}>
              {m.runs.length === 0 ? (
                <div className={tw('rounded-panel border border-line-default bg-surface-panel p-relaxed text-center space-y-snug')}>
                  <span className={`iconify lucide--inbox text-slate-400 mx-auto ${tw('size-icon-md')}`} />
                  <p className={tw('text-body font-emphasis text-fg-default')}>No runs dispatched yet</p>
                  <p className={tw('text-caption text-fg-muted')}>
                    Launch an issue or stages pipeline run from the button above or via Telegram /pipeline.
                  </p>
                </div>
              ) : (
                m.runs.map((run) => {
                  const isSelected = selectedRun?.run_id === run.run_id;
                  return (
                    <button
                      key={run.run_id}
                      type="button"
                      onClick={() => {
                        m.selectRun(run.run_id);
                      }}
                      className={`w-full text-left rounded-xl border p-3.5 transition cursor-pointer ${
                        isSelected
                          ? 'bg-slate-900 border-sky-500/70 shadow-sm shadow-sky-500/10'
                          : 'bg-slate-900/60 border-slate-800 hover:border-slate-700'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="text-[11px] uppercase font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                            {run.kind}
                          </span>
                          <span className="text-sm font-semibold text-slate-100 truncate">
                            {run.target}
                          </span>
                        </div>
                        <span className={`text-[11px] font-mono px-2 py-0.5 rounded border ${statusBadgeClasses(run.status)}`}>
                          {run.status}
                        </span>
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-400">
                        <span>{run.run_id}</span>
                        {run.worktree_branch && <span>branch: {run.worktree_branch}</span>}
                        {run.current_stage && <span>stage: {run.current_stage}</span>}
                        {run.pid && <span>pid: {run.pid}</span>}
                      </div>
                    </button>
                  );
                })
              )}
            </div>

            {/* Selected Run Detail & Live SSE Stages */}
            <div className={tw('lg:col-span-7')}>
              {!selectedRun ? (
                <div className={tw('rounded-panel border border-line-default bg-surface-panel p-relaxed text-caption text-fg-muted')}>
                  Select a run on the left to inspect stage telemetry, logs, and controls.
                </div>
              ) : (
                <div className={tw('rounded-panel border border-line-default bg-surface-panel p-relaxed space-y-normal')}>
                  <div className={tw('flex flex-wrap items-start justify-between gap-normal border-b border-line-default pb-normal')}>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-base font-bold text-slate-100">{selectedRun.target}</h3>
                        <span className={`text-xs font-mono px-2 py-0.5 rounded border ${statusBadgeClasses(effectiveStatus)}`}>
                          {effectiveStatus}
                        </span>
                        {m.sseActiveRunId === selectedRun.run_id && (
                          <span className="text-[11px] font-mono text-emerald-400 flex items-center gap-1">
                            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                            SSE Live
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-mono text-slate-400 mt-1">
                        Run ID: {selectedRun.run_id}
                        {selectedRun.worktree_branch ? ` | Worktree: ${selectedRun.worktree_branch}` : ''}
                      </p>
                      {(m.liveRunOverride?.reason || selectedRun.reason) && (
                        <p className="text-xs text-amber-300 mt-1">
                          {m.liveRunOverride?.reason || selectedRun.reason}
                        </p>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      {canStop && (
                        <button
                          type="button"
                          disabled={m.actionPending}
                          onClick={() => {
                            void m.stopRun(selectedRun.run_id);
                          }}
                          className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 disabled:opacity-50 text-xs font-semibold text-white cursor-pointer"
                        >
                          Stop Run
                        </button>
                      )}
                    </div>
                  </div>

                  {m.actionError && (
                    <div className={`${tw('rounded-panel p-normal text-caption')} border border-rose-700/60 bg-rose-950/40 text-rose-200`}>
                      {m.actionError}
                    </div>
                  )}

                  {canResume && (
                    <div className={`${tw('rounded-panel p-normal space-y-tight')} border border-amber-700/50 bg-amber-950/20`}>
                      <h4 className={`${tw('text-caption font-emphasis')} text-amber-200`}>
                        Resume Paused / Interrupted Run
                      </h4>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                        <input
                          type="text"
                          value={m.resumeAnswer}
                          placeholder="Optional answer / human_input"
                          onChange={(e) => {
                            m.resumeAnswer = e.currentTarget.value;
                          }}
                          className="sm:col-span-2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
                        />
                        <input
                          type="text"
                          value={m.resumeFromStage}
                          placeholder="from_stage (optional)"
                          onChange={(e) => {
                            m.resumeFromStage = e.currentTarget.value;
                          }}
                          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
                        />
                      </div>
                      <div className="flex justify-end">
                        <button
                          type="button"
                          disabled={m.actionPending}
                          onClick={() => {
                            void m.resumeRun(selectedRun);
                          }}
                          className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-xs font-semibold text-white cursor-pointer"
                        >
                          Resume Execution
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Stage Breakdown */}
                  <div className={tw('space-y-tight')}>
                    <h4 className={tw('text-caption font-emphasis text-fg-muted uppercase font-code')}>
                      Stages ({stages.length})
                    </h4>
                    {stages.length === 0 ? (
                      <p className={tw('text-caption text-fg-muted')}>Waiting for first stage event...</p>
                    ) : (
                      <div className={tw('space-y-tight')}>
                        {stages.map((st) => (
                          <div
                            key={st.id}
                            className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="font-mono font-semibold text-slate-200">{st.id}</span>
                                {st.runtime && (
                                  <span className="font-mono text-[10px] text-slate-400">
                                    {st.runtime}
                                    {st.model ? `/${st.model}` : ''}
                                  </span>
                                )}
                              </div>
                              {st.detail && (
                                <p className="text-[11px] text-slate-400 truncate mt-0.5">{st.detail}</p>
                              )}
                            </div>
                            <span className={`font-mono text-[11px] px-2 py-0.5 rounded border shrink-0 ${statusBadgeClasses(st.status)}`}>
                              {st.status}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Live SSE Tail */}
                  <div className={tw('space-y-tight')}>
                    <h4 className={tw('text-caption font-emphasis text-fg-muted uppercase font-code')}>
                      Live Stage Event Stream
                    </h4>
                    <div className="max-h-56 overflow-y-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-slate-300 space-y-1">
                      {m.liveEvents.length === 0 ? (
                        <span className="text-slate-500">No SSE stage events received yet.</span>
                      ) : (
                        m.liveEvents.map((ev, idx) => (
                          <div key={`${ev.event || 'ev'}-${idx}`} className="break-words">
                            <span className="text-sky-400">[{ev.event || 'event'}]</span>{' '}
                            {ev.id ? <span className="text-slate-200">{ev.id} </span> : null}
                            {ev.status ? <span className="text-emerald-300">({ev.status}) </span> : null}
                            <span>{ev.detail || ev.reason || ev.target || ''}</span>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      );
    },
  };

  c = useComponent(def, params ?? {});
  m = c.model;
  return c;
};

export const ActiveRunsPanel = toReact(useActiveRunsPanel);
