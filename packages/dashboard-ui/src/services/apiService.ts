import {
  registerAdapters,
  getMsgChannelSelector,
  type MsgProviderAdapter,
} from '@actdim/msgmesh/adapters';
import type { MsgBus, MsgStructBase } from '@actdim/msgmesh/contracts';
import { ApiException, DashboardApiClient } from '../api/client';
import { dashboardBus, type DashboardChannelPrefix } from '../bus';
import type { FullDashboardData } from '../types';
import { nextBackoffMs } from './sseReconnect';

export interface StartServiceOptions {
  deferSse?: boolean;
}

export function extractApiErrorMessage(err: unknown, fallback = 'Request failed'): string {
  if (err instanceof ApiException) {
    if (err.response) {
      try {
        const parsed: unknown = JSON.parse(err.response);
        if (
          typeof parsed === 'object' &&
          parsed !== null &&
          'detail' in parsed &&
          typeof parsed.detail === 'string'
        ) {
          return parsed.detail;
        }
      } catch {
        // Fall through to plain response/message
      }
    }
    return err.message || fallback;
  }
  if (err instanceof Error) {
    return err.message || fallback;
  }
  return fallback;
}

/**
 * Service Provider wrapping NSwag DashboardApiClient via standard MsgMesh dynamic adapters
 * with same-origin cookie credentials and X-CSRF-Token injection for mutating requests.
 */
export class DashboardApiService {
  private static instance: DashboardApiService | null = null;
  private sseSource: EventSource | null = null;
  private sseReconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private sseReconnectAttempt = 0;
  private client: DashboardApiClient;
  private csrfToken: string | null = null;

  constructor() {
    const httpAdapter = {
      fetch: async (url: RequestInfo, init?: RequestInit): Promise<Response> => {
        const method = (init?.method ?? 'GET').toUpperCase();
        const headers = new Headers(init?.headers);
        if (
          this.csrfToken &&
          method !== 'GET' &&
          method !== 'HEAD' &&
          method !== 'OPTIONS'
        ) {
          headers.set('X-CSRF-Token', this.csrfToken);
        }
        const nextInit: RequestInit = {
          ...init,
          credentials: 'same-origin',
          headers,
        };
        const resp = await window.fetch(url, nextInit);
        if (resp.status === 401 && !String(url).includes('/api/auth/')) {
          dashboardBus.send({
            channel: 'APP.AUTH.REQUIRED',
          });
        }
        return resp;
      },
    };
    this.client = new DashboardApiClient('', httpAdapter);
  }

  static start(options?: StartServiceOptions): DashboardApiService {
    if (!this.instance) {
      this.instance = new DashboardApiService();
      this.instance.registerAdapter();
    }
    if (!options?.deferSse) {
      this.instance.connectSSE();
    }
    return this.instance;
  }

  static stop(): void {
    if (this.instance) {
      this.instance.closeSSE();
      this.instance = null;
    }
  }

  static setCsrfToken(token: string | null): void {
    if (this.instance) {
      this.instance.csrfToken = token;
    }
  }

  static connectEvents(): void {
    if (this.instance) {
      this.instance.connectSSE();
    }
  }

  static stopEvents(): void {
    if (this.instance) {
      this.instance.closeSSE();
    }
  }

  private registerAdapter() {
    const services: Record<DashboardChannelPrefix, DashboardApiClient> = {
      'API.DASHBOARD.': this.client,
    };

    const adapters: MsgProviderAdapter[] = Object.entries(services).map(
      ([_, service]) => ({
        service,
        channelSelector: getMsgChannelSelector(services),
      }),
    );

    registerAdapters(
      dashboardBus as unknown as MsgBus<MsgStructBase>,
      adapters,
    );
  }

  private closeSSE() {
    if (this.sseReconnectTimer !== null) {
      clearTimeout(this.sseReconnectTimer);
      this.sseReconnectTimer = null;
    }
    if (this.sseSource) {
      this.sseSource.close();
      this.sseSource = null;
    }
    dashboardBus.send({
      channel: 'APP.SSE.STATUS',
      payload: { connected: false },
    });
  }

  private connectSSE() {
    if (this.sseSource) {
      return;
    }
    try {
      this.sseSource = new EventSource('/api/events');

      this.sseSource.onopen = () => {
        this.sseReconnectAttempt = 0;
        dashboardBus.send({
          channel: 'APP.SSE.STATUS',
          payload: { connected: true },
        });
      };

      this.sseSource.addEventListener('reload', async () => {
        try {
          const data: FullDashboardData = await this.client.getFullData();
          dashboardBus.send({
            channel: 'APP.DATA.UPDATED',
            payload: data,
          });
        } catch (err) {
          console.error('[SSE] Failed refreshing data:', err);
        }
      });

      this.sseSource.addEventListener('run_update', () => {
        dashboardBus.send({
          channel: 'APP.RUNS.REFRESH',
        });
      });

      this.sseSource.onerror = () => {
        dashboardBus.send({
          channel: 'APP.SSE.STATUS',
          payload: { connected: false },
        });
        const source = this.sseSource;
        // CONNECTING: the browser reconnects itself and resends Last-Event-ID.
        // CLOSED: connection refused; reconnect manually with backoff.
        if (source && source.readyState === EventSource.CLOSED) {
          source.close();
          this.sseSource = null;
          this.scheduleSseReconnect();
        }
      };
    } catch {
      dashboardBus.send({
        channel: 'APP.SSE.STATUS',
        payload: { connected: false },
      });
      this.scheduleSseReconnect();
    }
  }

  private scheduleSseReconnect() {
    if (this.sseReconnectTimer !== null) {
      return;
    }
    const delay = nextBackoffMs(this.sseReconnectAttempt);
    this.sseReconnectAttempt += 1;
    this.sseReconnectTimer = setTimeout(() => {
      this.sseReconnectTimer = null;
      this.connectSSE();
    }, delay);
  }
}
