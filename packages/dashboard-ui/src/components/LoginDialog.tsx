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
import type {
  AuthChallengeCreateResponse,
  AuthStatusResponse,
  TelegramWidgetAuthRequest,
} from '../types';
import { DashboardAppMsgStruct, DashboardMsgChannels } from '../bus';
import { extractApiErrorMessage } from '../services/apiService';

declare global {
  interface Window {
    onAlongTelegramAuth?: (user: TelegramWidgetAuthRequest) => void;
  }
}

export type LoginDialogBodyStruct = ComponentStruct<
  DashboardAppMsgStruct,
  {
    props: {
      authStatus: AuthStatusResponse | null;
      challenge: AuthChallengeCreateResponse | null;
      loading: boolean;
      polling: boolean;
      copied: boolean;
      widgetLoaded: boolean;
      error: string | null;
      statusMessage: string | null;
      onRequestChallenge: () => void;
      onCopyCommand: () => void;
      onLoadWidget: () => void;
      onClose: () => void;
    };
  }
>;

export const useLoginDialogBody = (
  params: ComponentParams<LoginDialogBodyStruct>,
): Component<LoginDialogBodyStruct> => {
  let m: ComponentModel<LoginDialogBodyStruct>;

  const def: ComponentDef<LoginDialogBodyStruct> = {
    regType: 'LoginDialogBody',
    props: {
      authStatus: null,
      challenge: null,
      loading: false,
      polling: false,
      copied: false,
      widgetLoaded: false,
      error: null,
      statusMessage: null,
      onRequestChallenge: prop<() => void>({
        initialValue: () => {},
        reactive: false,
      }),
      onCopyCommand: prop<() => void>({
        initialValue: () => {},
        reactive: false,
      }),
      onLoadWidget: prop<() => void>({
        initialValue: () => {},
        reactive: false,
      }),
      onClose: prop<() => void>({
        initialValue: () => {},
        reactive: false,
      }),
    },
    view: () => {
      const operatorsConfigured = Boolean(m.authStatus?.operators_configured);
      const widgetEnabled = Boolean(
        m.authStatus?.login_widget_enabled && m.authStatus?.bot_username,
      );

      return (
        <div className={tw('bg-surface-panel text-fg-default p-relaxed space-y-normal')}>
          <div className={tw('flex items-start justify-between gap-normal border-b border-line-default pb-normal')}>
            <div className={tw('flex items-center gap-snug')}>
              <span className={`iconify lucide--shield-check text-sky-400 shrink-0 ${tw('size-icon-md')}`} />
              <div>
                <h2 className={tw('text-body font-emphasis text-fg-default')}>
                  Operator Authentication Required
                </h2>
                <p className={tw('text-caption text-fg-muted')}>
                  Verify your allowlisted Telegram operator identity to unlock runs and repository state.
                </p>
              </div>
            </div>
            {m.authStatus?.authenticated && (
              <button
                type="button"
                onClick={() => {
                  m.onClose();
                }}
                className={tw('text-fg-muted hover:text-fg-default p-tight rounded-control cursor-pointer')}
                title="Close dialog"
              >
                <span className={`iconify lucide--x ${tw('size-icon-sm')}`} />
              </button>
            )}
          </div>

          {!operatorsConfigured && (
            <div className={`${tw('rounded-panel p-normal text-caption space-y-tight')} border border-amber-700/60 bg-amber-950/40 text-amber-200`}>
              <p className={tw('font-emphasis')}>No operators configured in host service configuration.</p>
              <p className={tw('text-fg-muted font-code text-micro')}>
                Add your numeric Telegram user ID under &quot;operators:&quot; in ~/.along/config.yaml (&quot;service:&quot; or &quot;repos:&quot;) and restart &quot;along serve&quot;.
              </p>
            </div>
          )}

          {m.error && (
            <div className={`${tw('rounded-panel p-normal text-caption')} border border-rose-700/60 bg-rose-950/40 text-rose-200`}>
              {m.error}
            </div>
          )}

          {m.statusMessage && (
            <div className={`${tw('rounded-panel p-normal text-caption')} border border-emerald-700/60 bg-emerald-950/40 text-emerald-200`}>
              {m.statusMessage}
            </div>
          )}

          {operatorsConfigured && (
            <div className={tw('space-y-normal')}>
              {!m.challenge ? (
                <button
                  type="button"
                  disabled={m.loading}
                  onClick={() => {
                    m.onRequestChallenge();
                  }}
                  className={`${tw('w-full py-snug px-normal rounded-control text-body font-emphasis flex items-center justify-center gap-tight cursor-pointer transition')} bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white`}
                >
                  <span className={`iconify ${m.loading ? 'lucide--loader-2 animate-spin' : 'lucide--send'} ${tw('size-icon-sm')}`} />
                  <span>{m.loading ? 'Generating single-use login code...' : 'Sign In via Telegram Bot Challenge'}</span>
                </button>
              ) : (
                <div className={tw('rounded-panel border border-line-default bg-surface-inset p-normal space-y-normal')}>
                  <div className={tw('flex items-center justify-between gap-tight')}>
                    <span className={tw('text-caption font-emphasis text-fg-default')}>
                      Step 1: Send this single-use code to your Telegram bot
                    </span>
                    {m.polling && (
                      <span className={`${tw('inline-flex items-center gap-tight text-micro font-code')} text-sky-400`}>
                        <span className={`iconify lucide--loader-2 animate-spin ${tw('size-icon-sm')}`} />
                        Waiting for approval...
                      </span>
                    )}
                  </div>

                  {m.challenge.telegram_url && (
                    <a
                      href={m.challenge.telegram_url}
                      target="_blank"
                      rel="noreferrer"
                      className={`${tw('w-full py-snug px-normal rounded-control text-body font-emphasis flex items-center justify-center gap-tight transition')} bg-sky-600 hover:bg-sky-500 text-white`}
                    >
                      <span className={`iconify lucide--external-link ${tw('size-icon-sm')}`} />
                      <span>Open @{m.authStatus?.bot_username} in Telegram</span>
                    </a>
                  )}

                  <div className={`${tw('flex items-center justify-between gap-tight rounded-control border border-line-default px-normal py-snug')} bg-slate-950`}>
                    <code className={`${tw('text-caption font-code break-all')} text-sky-300 select-all`}>
                      {m.challenge.manual_command}
                    </code>
                    <button
                      type="button"
                      onClick={() => {
                        m.onCopyCommand();
                      }}
                      className={`${tw('px-snug py-tight rounded-control text-micro font-code shrink-0 cursor-pointer transition')} bg-slate-800 hover:bg-slate-700 text-slate-200`}
                    >
                      {m.copied ? 'Copied' : 'Copy'}
                    </button>
                  </div>

                  <p className={tw('text-micro text-fg-muted')}>
                    Or send deep-link command: <code className={`${tw('font-code')} text-slate-300`}>{m.challenge.bot_deep_link_command}</code>
                  </p>

                  <div className={tw('flex justify-end')}>
                    <button
                      type="button"
                      onClick={() => {
                        m.onRequestChallenge();
                      }}
                      className={`${tw('text-micro font-code cursor-pointer')} text-sky-400 hover:text-sky-300`}
                    >
                      Generate new challenge code
                    </button>
                  </div>
                </div>
              )}

              {widgetEnabled && (
                <div className={tw('border-t border-line-default pt-normal space-y-tight')}>
                  <div className={tw('flex items-center justify-between gap-tight')}>
                    <span className={tw('text-micro text-fg-muted')}>
                      HTTPS Public Access ({m.authStatus?.public_url})
                    </span>
                    {!m.widgetLoaded && (
                      <button
                        type="button"
                        onClick={() => {
                          m.onLoadWidget();
                        }}
                        className={`${tw('text-micro font-emphasis cursor-pointer')} text-sky-400 hover:text-sky-300`}
                      >
                        Load Telegram Login Widget
                      </button>
                    )}
                  </div>
                  <div id="along-telegram-widget-slot" className="min-h-[20px] flex justify-center" />
                </div>
              )}
            </div>
          )}
        </div>
      );
    },
  };

  const c = useComponent(def, params);
  m = c.model;
  return c;
};

export type LoginDialogStruct = ComponentStruct<
  DashboardAppMsgStruct,
  {
    props: {
      isOpen: boolean;
      authStatus: AuthStatusResponse | null;
      onAuthenticated: (status: AuthStatusResponse) => void;
      onClose: () => void;
      challenge: AuthChallengeCreateResponse | null;
      loading: boolean;
      polling: boolean;
      copied: boolean;
      widgetLoaded: boolean;
      error: string | null;
      statusMessage: string | null;
    };
    msgScope: {
      publish: DashboardMsgChannels<
        | 'API.DASHBOARD.CREATEAUTHCHALLENGE'
        | 'API.DASHBOARD.POLLAUTHCHALLENGE'
        | 'API.DASHBOARD.GETAUTHSTATUS'
        | 'API.DASHBOARD.LOGINTELEGRAMWIDGET'
      >;
    };
    actions: {
      startChallenge: () => Promise<void>;
      pollOnce: () => Promise<void>;
      copyCommand: () => void;
      loadWidget: () => void;
      close: () => void;
    };
    children: {
      body: LoginDialogBodyStruct;
      dialog: DialogStruct;
    };
  }
>;

export const useLoginDialog = (
  params?: ComponentParams<LoginDialogStruct>,
): Component<LoginDialogStruct> => {
  let c: Component<LoginDialogStruct>;
  let m: ComponentModel<LoginDialogStruct>;
  let pollTimer: number | null = null;

  const stopPolling = () => {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
    m.polling = false;
  };

  const def: ComponentDef<LoginDialogStruct> = {
    regType: 'LoginDialog',
    props: {
      isOpen: false,
      authStatus: null,
      onAuthenticated: prop<(status: AuthStatusResponse) => void>({
        initialValue: () => {},
        reactive: false,
      }),
      onClose: prop<() => void>({
        initialValue: () => {},
        reactive: false,
      }),
      challenge: null,
      loading: false,
      polling: false,
      copied: false,
      widgetLoaded: false,
      error: null,
      statusMessage: null,
    },
    actions: {
      startChallenge: async () => {
        stopPolling();
        m.loading = true;
        m.error = null;
        m.statusMessage = null;
        m.copied = false;
        try {
          const resp = await c.msgBus.request({
            channel: 'API.DASHBOARD.CREATEAUTHCHALLENGE',
            group: 'in',
            options: { timeout: 10000, abortSignal: new AbortController().signal },
          });
          m.challenge = resp.payload ?? null;
          if (m.challenge) {
            m.polling = true;
            pollTimer = window.setInterval(() => {
              void m.pollOnce();
            }, 2000);
          }
        } catch (err: unknown) {
          m.error = extractApiErrorMessage(err, 'Failed to create login challenge');
        } finally {
          m.loading = false;
        }
      },
      pollOnce: async () => {
        if (!m.challenge) {
          stopPolling();
          return;
        }
        try {
          const resp = await c.msgBus.request({
            channel: 'API.DASHBOARD.POLLAUTHCHALLENGE',
            group: 'in',
            payload: [m.challenge.challenge_id],
            options: { timeout: 10000, abortSignal: new AbortController().signal },
          });
          const state = resp.payload;
          if (!state) {
            return;
          }
          if (state.status === 'approved' && state.authenticated) {
            stopPolling();
            m.statusMessage = `Signed in as ${state.operator_name || state.user_id || 'operator'}.`;
            const statusResp = await c.msgBus.request({
              channel: 'API.DASHBOARD.GETAUTHSTATUS',
              group: 'in',
              options: { timeout: 10000, abortSignal: new AbortController().signal },
            });
            m.challenge = null;
            if (statusResp.payload) {
              m.onAuthenticated(statusResp.payload);
            }
          } else if (state.status === 'not_found' || state.status === 'denied') {
            stopPolling();
            m.challenge = null;
            m.error =
              state.status === 'denied'
                ? 'Access denied for this Telegram account.'
                : 'Login challenge expired or was already used. Request a new code.';
          }
        } catch (err: unknown) {
          stopPolling();
          m.error = extractApiErrorMessage(err, 'Challenge polling error');
        }
      },
      copyCommand: () => {
        if (!m.challenge) {
          return;
        }
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
          void navigator.clipboard.writeText(m.challenge.manual_command);
          m.copied = true;
        }
      },
      loadWidget: () => {
        const botUsername = m.authStatus?.bot_username;
        if (!botUsername || m.widgetLoaded) {
          return;
        }
        const slot = document.getElementById('along-telegram-widget-slot');
        if (!slot) {
          return;
        }
        window.onAlongTelegramAuth = async (userPayload: TelegramWidgetAuthRequest) => {
          m.error = null;
          try {
            const resp = await c.msgBus.request({
              channel: 'API.DASHBOARD.LOGINTELEGRAMWIDGET',
              group: 'in',
              payload: [userPayload],
              options: { timeout: 10000, abortSignal: new AbortController().signal },
            });
            stopPolling();
            if (resp.payload) {
              m.onAuthenticated(resp.payload);
            }
          } catch (err: unknown) {
            m.error = extractApiErrorMessage(err, 'Telegram Login Widget verification failed');
          }
        };
        slot.replaceChildren();
        const script = document.createElement('script');
        script.async = true;
        script.src = 'https://telegram.org/js/telegram-widget.js?22';
        script.setAttribute('data-telegram-login', botUsername);
        script.setAttribute('data-size', 'large');
        script.setAttribute('data-onauth', 'onAlongTelegramAuth(user)');
        script.setAttribute('data-request-access', 'write');
        slot.appendChild(script);
        m.widgetLoaded = true;
      },
      close: () => {
        if (!m.authStatus?.authenticated) {
          return;
        }
        stopPolling();
        m.onClose();
      },
    },
    events: {
      onDestroy: () => {
        stopPolling();
        delete window.onAlongTelegramAuth;
      },
    },
    children: {
      body: useLoginDialogBody({
        authStatus: bindProp(() => m, 'authStatus'),
        challenge: bindProp(() => m, 'challenge'),
        loading: bindProp(() => m, 'loading'),
        polling: bindProp(() => m, 'polling'),
        copied: bindProp(() => m, 'copied'),
        widgetLoaded: bindProp(() => m, 'widgetLoaded'),
        error: bindProp(() => m, 'error'),
        statusMessage: bindProp(() => m, 'statusMessage'),
        onRequestChallenge: () => {
          void m.startChallenge();
        },
        onCopyCommand: () => {
          m.copyCommand();
        },
        onLoadWidget: () => {
          m.loadWidget();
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
          zIndex: 1500,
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
            backdropFilter: 'blur(6px)',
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

export const LoginDialog = toReact(useLoginDialog);
