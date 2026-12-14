// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { createMsgBus } from '@actdim/msgmesh/core';
import type { MsgBus } from '@actdim/msgmesh/contracts';
import type { Component } from '@actdim/dynstruct/componentModel/contracts';
import { ComponentContextProvider } from '@actdim/dynstruct/componentModel/react/componentContext';
import { dashboardBus, type DashboardAppMsgStruct } from '../bus';
import type { AuthStatusResponse, CreateRunRequest, RunSummarySchema } from '../types';
import { DashboardApiService } from '../services/apiService';
import {
  useActiveRunsPanel,
  type ActiveRunsPanelStruct,
} from './ActiveRunsPanel';
import {
  useLoginDialogBody,
  type LoginDialogBodyStruct,
} from './LoginDialog';
import {
  useRunLauncherModal,
  type RunLauncherModalStruct,
} from './RunLauncherModal';

declare global {
  var IS_REACT_ACT_ENVIRONMENT: boolean | undefined;
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function makeSampleRun(status: string, runId = 'run-test-1'): RunSummarySchema {
  return {
    run_id: runId,
    kind: 'issue',
    target: 'feat--sample',
    slug: 'sample',
    pipeline: undefined,
    status,
    dry_run: false,
    worktree: true,
    worktree_slug: 'feat--sample',
    worktree_branch: 'along/feat--sample',
    pid: status === 'running' ? 4321 : undefined,
    chat_id: undefined,
    requested_by: '1001',
    telegram_message_id: undefined,
    created_at: '2026-12-08T12:00:00Z',
    started_at: '2026-12-08T12:00:01Z',
    finished_at: undefined,
    exit_code: undefined,
    current_stage: 'implement',
    from_stage: undefined,
    resume: false,
    stages: [
      {
        id: 'implement',
        status: status === 'needs-input' ? 'needs-input' : 'running',
        attempt: 1,
        runtime: 'claude-code',
        model: undefined,
        effort: undefined,
        duration_ms: 120,
        detail: status === 'needs-input' ? 'Clarify target host' : 'Editing files',
      },
    ],
    reason: status === 'needs-input' ? 'Clarify target host' : undefined,
  };
}

describe('Service Mode UI Components and CSRF Adapter', () => {
  let container: HTMLDivElement;
  let root: Root;
  let msgBus: MsgBus<DashboardAppMsgStruct>;

  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    msgBus = createMsgBus<DashboardAppMsgStruct>();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    DashboardApiService.stop();
    vi.restoreAllMocks();
  });

  it('DashboardApiService injects X-CSRF-Token on mutating requests and signals APP.AUTH.REQUIRED on 401', async () => {
    const fetchCalls: Array<{ url: string; method: string; csrf: string | null; creds: RequestCredentials | undefined }> = [];
    const sampleRun = makeSampleRun('queued', 'run-csrf-1');
    vi.spyOn(window, 'fetch').mockImplementation(async (url, init) => {
      const headers = new Headers(init?.headers);
      const method = (init?.method ?? 'GET').toUpperCase();
      fetchCalls.push({
        url: String(url),
        method,
        csrf: headers.get('X-CSRF-Token'),
        creds: init?.credentials,
      });
      if (String(url).includes('/stop')) {
        return new Response(JSON.stringify({ detail: 'Auth required' }), { status: 401 });
      }
      return new Response(JSON.stringify(method === 'POST' ? sampleRun : [sampleRun]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });

    let authRequiredFired = false;
    dashboardBus.on({
      channel: 'APP.AUTH.REQUIRED',
      group: 'in',
      callback: () => {
        authRequiredFired = true;
      },
    });

    DashboardApiService.start({ deferSse: true });
    DashboardApiService.setCsrfToken('csrf-secret-xyz');

    await dashboardBus.request({
      channel: 'API.DASHBOARD.LISTSUPERVISORRUNS',
      group: 'in',
      payload: [undefined, 10],
      options: { timeout: 5000, abortSignal: new AbortController().signal },
    });

    const createBody: CreateRunRequest = {
      kind: 'issue',
      slug: 'sample',
      pipeline: undefined,
      runtime: undefined,
      model: undefined,
      effort: undefined,
      timeout: undefined,
      worktree: true,
      dry_run: false,
      from_stage: undefined,
      set_vars: {},
      chat_id: undefined,
    };
    await dashboardBus.request({
      channel: 'API.DASHBOARD.CREATESUPERVISORRUN',
      group: 'in',
      payload: [createBody],
      options: { timeout: 5000, abortSignal: new AbortController().signal },
    });

    expect(fetchCalls[0].method).toBe('GET');
    expect(fetchCalls[0].csrf).toBeNull();
    expect(fetchCalls[0].creds).toBe('same-origin');

    expect(fetchCalls[1].method).toBe('POST');
    expect(fetchCalls[1].csrf).toBe('csrf-secret-xyz');
    expect(fetchCalls[1].creds).toBe('same-origin');

    await expect(
      dashboardBus.request({
        channel: 'API.DASHBOARD.STOPSUPERVISORRUN',
        group: 'in',
        payload: ['run-csrf-1'],
        options: { timeout: 5000, abortSignal: new AbortController().signal },
      }),
    ).rejects.toThrow();
    expect(authRequiredFired).toBe(true);
  });

  it('ActiveRunsPanel dispatches stop and resume requests via MsgBus', async () => {
    const stoppedIds: string[] = [];
    const resumedPayloads: Array<[string, string | undefined]> = [];

    msgBus.provide({
      channel: 'API.DASHBOARD.STOPSUPERVISORRUN',
      group: 'in',
      callback: (msg) => {
        const runId = Array.isArray(msg.payload) ? String(msg.payload[0] ?? '') : '';
        stoppedIds.push(runId);
        return makeSampleRun('cancelled', runId);
      },
    });
    msgBus.provide({
      channel: 'API.DASHBOARD.RESUMESUPERVISORRUN',
      group: 'in',
      callback: (msg) => {
        const runId = Array.isArray(msg.payload) ? String(msg.payload[0] ?? '') : '';
        const answer = Array.isArray(msg.payload) ? msg.payload[1]?.answer : undefined;
        resumedPayloads.push([runId, answer]);
        return makeSampleRun('queued', runId);
      },
    });

    let panelComp!: Component<ActiveRunsPanelStruct>;
    const runs = [makeSampleRun('running', 'run-active-1'), makeSampleRun('needs-input', 'run-paused-2')];
    const Host = () => {
      panelComp = useActiveRunsPanel({
        runs,
        loading: false,
        onOpenLaunchModal: () => {},
        onRunsChanged: async () => {},
      });
      return <panelComp.View />;
    };

    await act(async () => {
      root.render(
        <ComponentContextProvider value={{ msgBus }}>
          <Host />
        </ComponentContextProvider>,
      );
    });

    expect(container.textContent).toContain('run-active-1');
    await act(async () => {
      await panelComp.model.stopRun('run-active-1');
    });
    expect(stoppedIds).toEqual(['run-active-1']);

    await act(async () => {
      panelComp.model.resumeAnswer = 'Use port 8787';
      await panelComp.model.resumeRun(runs[1]);
    });
    expect(resumedPayloads).toEqual([['run-paused-2', 'Use port 8787']]);
  });

  it('LoginDialogBody renders single-use Bot challenge and warning when no operators configured', async () => {
    const emptyAuth: AuthStatusResponse = {
      service_mode: true,
      authenticated: false,
      user_id: undefined,
      operator_name: undefined,
      provider: undefined,
      csrf_token: undefined,
      login_widget_enabled: false,
      bot_username: 'along_bot',
      public_url: undefined,
      operators_configured: false,
    };

    let bodyComp!: Component<LoginDialogBodyStruct>;
    const Host = () => {
      bodyComp = useLoginDialogBody({
        authStatus: emptyAuth,
        challenge: null,
        loading: false,
        polling: false,
        copied: false,
        widgetLoaded: false,
        error: null,
        statusMessage: null,
        onRequestChallenge: () => {},
        onCopyCommand: () => {},
        onLoadWidget: () => {},
        onClose: () => {},
      });
      return <bodyComp.View />;
    };

    await act(async () => {
      root.render(
        <ComponentContextProvider value={{ msgBus }}>
          <Host />
        </ComponentContextProvider>,
      );
    });
    expect(container.textContent).toContain('No operators configured');

    await act(async () => {
      bodyComp.model.authStatus = { ...emptyAuth, operators_configured: true };
      bodyComp.model.challenge = {
        challenge_id: 'ch-1',
        expires_at: 9999999999,
        bot_deep_link_command: '/start login_abc123',
        manual_command: '/login abc123',
        telegram_url: 'https://t.me/along_bot?start=login_abc123',
      };
    });
    expect(container.textContent).toContain('/login abc123');
    expect(container.textContent).toContain('Open @along_bot in Telegram');
  });

  it('RunLauncherModal submits CreateRunRequest via MsgBus', async () => {
    const launchedTargets: Array<string | undefined> = [];
    msgBus.provide({
      channel: 'API.DASHBOARD.CREATESUPERVISORRUN',
      group: 'in',
      callback: (msg) => {
        const slug = Array.isArray(msg.payload) ? msg.payload[0]?.slug : undefined;
        launchedTargets.push(slug);
        return makeSampleRun('queued', 'run-new-99');
      },
    });

    let modalComp!: Component<RunLauncherModalStruct>;
    const Host = () => {
      modalComp = useRunLauncherModal({
        isOpen: true,
        issues: [],
        pipelines: ['default'],
        onLaunched: () => {},
        onClose: () => {},
      });
      return <modalComp.View />;
    };

    await act(async () => {
      root.render(
        <ComponentContextProvider value={{ msgBus }}>
          <Host />
        </ComponentContextProvider>,
      );
    });

    await act(async () => {
      modalComp.model.selectedSlug = 'sample';
      await modalComp.model.submit();
    });
    expect(launchedTargets).toEqual(['sample']);
  });

  it('RunLauncherModal renders resolved default runtime or unset label', async () => {
    let modalComp!: Component<RunLauncherModalStruct>;
    const Host = () => {
      modalComp = useRunLauncherModal({
        isOpen: true,
        issues: [],
        pipelines: ['default'],
        defaultRuntime: undefined,
        onLaunched: () => {},
        onClose: () => {},
      });
      return <modalComp.View />;
    };

    await act(async () => {
      root.render(
        <ComponentContextProvider value={{ msgBus }}>
          <Host />
        </ComponentContextProvider>,
      );
    });
    expect(document.body.textContent).toContain('Default (unset)');

    await act(async () => {
      modalComp.model.defaultRuntime = 'claude-code';
    });
    expect(document.body.textContent).toContain('Default (claude-code)');
  });
});
