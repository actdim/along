// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, Root } from 'react-dom/client';
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { createMsgBus } from '@actdim/msgmesh/core';
import type { MsgBus } from '@actdim/msgmesh/contracts';
import type { Component } from '@actdim/dynstruct/componentModel/contracts';
import { ComponentContextProvider } from '@actdim/dynstruct/componentModel/react/componentContext';
import { useDashboardApp, type DashboardAppStruct } from './App';
import { useHeader, type HeaderStruct } from './components/Header';
import type { DashboardAppMsgStruct } from './bus';
import type { FullDashboardData } from './types';

vi.mock('./services/apiService', () => ({
  DashboardApiService: {
    start: vi.fn(),
    stop: vi.fn(),
  },
}));

declare global {
  var IS_REACT_ACT_ENVIRONMENT: boolean | undefined;
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const mockDashboardData: FullDashboardData = {
  repo_name: 'along',
  metrics: {
    total_issues: 1,
    open_issues: 1,
    in_progress_issues: 0,
    blocked_issues: 0,
    done_issues: 0,
    completion_pct: 0,
    bug_debt_ratio: 0,
    active_risks: 0,
    active_milestones: 0,
    total_kb_articles: 0,
    total_decisions: 0,
    total_sessions: 0,
    by_status: {
      open: 1,
      in_progress: 0,
      blocked: 0,
      done: 0,
      superseded: 0,
      cancelled: 0,
      duplicate: 0,
    },
    by_type: { feat: 0, bug: 1, debt: 0, task: 0, docs: 0 },
    by_priority: { critical: 0, high: 1, medium: 0, low: 0 },
    scan_timestamp: '2026-12-06 14:30:00',
    protocol_version: '4.9.1',
    verify_policy: 'tests: required (default)',
  },
  issues: [
    {
      id: 'bug--webdev-hud-csp-and-viewport',
      slug: 'webdev-hud-csp-and-viewport',
      protocol: 'along',
      type: 'bug',
      status: 'in-progress',
      priority: 'high',
      title: 'Fix webdev HUD CSP eval and responsive viewport',
      body: 'Make dashboard layout fluid across wide windows',
      file_path: '.along/ISSUES/bug--webdev-hud-csp-and-viewport.md',
      tags: ['webdev', 'dashboard'],
      created: '2026-12-06',
      updated: '2026-12-06',
      completed: undefined,
      agent: 'antigravity',
      milestone: undefined,
      blocked_by: [],
      related: [],
      parent: undefined,
      superseded_by: undefined,
      duplicate_of: undefined,
    },
  ],
  kb_articles: [],
  decisions: [],
  sessions: [],
  milestones: [],
  risks: [],
  spikes: [],
  graph: { nodes: [], edges: [] },
  context_text: '',
  issues_board_text: '',
};

describe('Dashboard responsive full-width layout', () => {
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
  });

  it('Header uses w-full without max-w-7xl width cap', async () => {
    let headerComp!: Component<HeaderStruct>;
    const Host = () => {
      headerComp = useHeader({
        repoName: 'along',
        scanTimestamp: '2026-12-06 14:30:00',
        sseConnected: true,
        protocolVersion: '4.9.1',
      });
      return <headerComp.View />;
    };

    await act(async () => {
      root.render(
        <ComponentContextProvider value={{ msgBus }}>
          <Host />
        </ComponentContextProvider>
      );
    });

    const headerInner = container.querySelector('header > div');
    expect(headerInner).not.toBeNull();
    expect(headerInner?.className).toContain('w-full');
    expect(headerInner?.className).not.toContain('max-w-7xl');
  });

  it('App tab bar and main workspace use w-full without max-w-7xl width cap', async () => {
    let appComp!: Component<DashboardAppStruct>;
    const Host = () => {
      appComp = useDashboardApp();
      return <appComp.View />;
    };

    await act(async () => {
      root.render(
        <ComponentContextProvider value={{ msgBus }}>
          <Host />
        </ComponentContextProvider>
      );
    });

    await act(async () => {
      appComp.model.data = mockDashboardData;
      appComp.model.loading = false;
      appComp.model.error = null;
    });

    const mainEl = container.querySelector('main');
    expect(mainEl).not.toBeNull();
    expect(mainEl?.className).toContain('w-full');
    expect(mainEl?.className).not.toContain('max-w-7xl');

    const tabBarWrapper = mainEl?.previousElementSibling?.firstElementChild;
    expect(tabBarWrapper).not.toBeNull();
    expect(tabBarWrapper?.className).toContain('w-full');
    expect(tabBarWrapper?.className).not.toContain('max-w-7xl');
  });
});
