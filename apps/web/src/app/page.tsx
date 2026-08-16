'use client';

import { useEffect, useRef, useState } from 'react';
import { createMessage, getBaseUrl, listMessages } from '@/lib/api';
import type { MessageResponse } from '@/lib/api';
import { useWorkspaceStore } from '@/stores/workspace';

interface BackendInfo {
  host: string;
  port: number;
  pid: number | null;
  state: string;
}

interface ReadyData {
  status: string;
  database: string;
  schema_version: number;
}

interface HealthData {
  status: string;
}

declare global {
  interface Window {
    electronAPI?: {
      getBackendUrl: () => Promise<string>;
      getBackendInfo: () => Promise<BackendInfo>;
      onBackendStatusChange: (callback: (info: BackendInfo) => void) => () => void;
    };
  }
}

export default function Home() {
  const [backendInfo, setBackendInfo] = useState<BackendInfo | null>(null);
  const [healthStatus, setHealthStatus] = useState<string>('checking');
  const [readyData, setReadyData] = useState<ReadyData | null>(null);
  const [readyError, setReadyError] = useState<string | null>(null);
  const [lastChecked, setLastChecked] = useState<string>('');
  const pollTimerRef = useRef<NodeJS.Timeout | null>(null);

  // Message panel — React-local state only; never in Zustand
  const [messages, setMessages] = useState<MessageResponse[]>([]);
  const [messageInput, setMessageInput] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [messageError, setMessageError] = useState<string | null>(null);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);

  const { activeWorkspaceId, activeConversationId } = useWorkspaceStore();

  // Fetch messages whenever the active conversation changes
  useEffect(() => {
    if (!activeWorkspaceId || !activeConversationId) {
      setMessages([]);
      setMessageError(null);
      return;
    }

    let cancelled = false;
    setIsLoadingMessages(true);
    setMessageError(null);

    listMessages(activeWorkspaceId, activeConversationId)
      .then((msgs) => {
        if (!cancelled) setMessages(msgs);
      })
      .catch((err) => {
        if (!cancelled)
          setMessageError(err instanceof Error ? err.message : 'Failed to load messages');
      })
      .finally(() => {
        if (!cancelled) setIsLoadingMessages(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeWorkspaceId, activeConversationId]);

  const handleSendMessage = async () => {
    const content = messageInput.trim();
    if (!content || !activeWorkspaceId || !activeConversationId || isSending) return;

    setIsSending(true);
    setMessageError(null);
    try {
      const created = await createMessage(activeWorkspaceId, activeConversationId, 'user', content);
      setMessages((prev) => [...prev, created]);
      setMessageInput('');
    } catch (err) {
      setMessageError(err instanceof Error ? err.message : 'Failed to send message');
    } finally {
      setIsSending(false);
    }
  };

  const handleMessageKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handleSendMessage();
  };

  useEffect(() => {
    if (typeof window !== 'undefined' && window.electronAPI) {
      window.electronAPI.getBackendInfo().then((info) => {
        setBackendInfo(info);
      }).catch(console.error);

      const unsubscribe = window.electronAPI.onBackendStatusChange((info) => {
        setBackendInfo(info);
      });

      return () => { if (unsubscribe) unsubscribe(); };
    }
  }, []);

  useEffect(() => {
    const checkStatus = async (): Promise<boolean> => {
      let isBackendReady = false;

      try {
        const baseUrl = await getBaseUrl();

        try {
          const healthRes = await fetch(`${baseUrl}/health`);
          if (healthRes.ok) {
            const hJson: HealthData = await healthRes.json();
            setHealthStatus(hJson.status);
          } else {
            setHealthStatus('error');
          }
        } catch {
          setHealthStatus('disconnected');
        }

        try {
          const readyRes = await fetch(`${baseUrl}/ready`);
          if (readyRes.ok) {
            const rJson: ReadyData = await readyRes.json();
            setReadyData(rJson);
            setReadyError(null);
            if (rJson.status === 'ready' && rJson.database === 'connected') {
              isBackendReady = true;
            }
          } else {
            setReadyData(null);
            setReadyError(`HTTP ${readyRes.status}`);
          }
        } catch (err) {
          setReadyData(null);
          setReadyError(err instanceof Error ? err.message : 'Connection failed');
        }
      } catch (err) {
        setHealthStatus('disconnected');
        setReadyData(null);
        setReadyError(err instanceof Error ? err.message : 'Backend URL unavailable');
      }

      setLastChecked(new Date().toLocaleTimeString());
      return isBackendReady;
    };

    checkStatus().then((ready) => {
      if (!ready) {
        if (pollTimerRef.current) clearInterval(pollTimerRef.current);
        pollTimerRef.current = setInterval(async () => {
          const nowReady = await checkStatus();
          if (nowReady && pollTimerRef.current) {
            clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
          }
        }, 1000);
      }
    });

    return () => {
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, [backendInfo]);

  const isReady = readyData?.status === 'ready';

  return (
    <div>
      <header className="header">
        <div className="header-title-row">
          <div className="title-group">
            <h1>Cozy Corner</h1>
            <p className="subtitle">Local-First AI Research Workspace</p>
          </div>
          <span className="phase-pill">Phase 5 Message Shell</span>
        </div>
      </header>

      {/* Active workspace display */}
      <section className="active-workspace-panel">
        <h2>Active Selection</h2>
        {activeWorkspaceId ? (
          <>
            <p className="active-workspace-name">Workspace selected</p>
            <p className="active-workspace-id">{activeWorkspaceId}</p>
            <p className="active-workspace-id">
              Conversation: {activeConversationId ?? 'None selected'}
            </p>
          </>
        ) : (
          <p className="no-workspace-hint">Select or create a workspace in the sidebar.</p>
        )}
      </section>

      {/* Message panel — shown only when a conversation is active */}
      {activeWorkspaceId && activeConversationId && (
        <section className="card" style={{ margin: '1rem', padding: '1rem' }}>
          <h2 style={{ marginBottom: '0.5rem' }}>Messages</h2>

          {isLoadingMessages && <p>Loading messages…</p>}

          {messageError && (
            <p style={{ color: 'var(--color-error, red)', marginBottom: '0.5rem' }}>
              {messageError}
            </p>
          )}

          <div
            style={{
              minHeight: '8rem',
              maxHeight: '24rem',
              overflowY: 'auto',
              border: '1px solid var(--color-border, #ccc)',
              borderRadius: '4px',
              padding: '0.5rem',
              marginBottom: '0.75rem',
            }}
          >
            {messages.length === 0 && !isLoadingMessages ? (
              <p style={{ color: 'var(--color-muted, #888)', fontSize: '0.875rem' }}>
                No messages yet. Type below to start.
              </p>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  style={{
                    marginBottom: '0.5rem',
                    padding: '0.4rem 0.6rem',
                    borderRadius: '4px',
                    background:
                      msg.role === 'user'
                        ? 'var(--color-user-bubble, #e8f0fe)'
                        : 'var(--color-assistant-bubble, #f1f3f4)',
                  }}
                >
                  <span
                    style={{
                      fontWeight: 600,
                      fontSize: '0.75rem',
                      textTransform: 'uppercase',
                      marginRight: '0.5rem',
                    }}
                  >
                    {msg.role}
                  </span>
                  <span>{msg.content}</span>
                </div>
              ))
            )}
          </div>

          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <input
              type="text"
              className="create-input"
              placeholder="Type a message…"
              value={messageInput}
              onChange={(e) => setMessageInput(e.target.value)}
              onKeyDown={handleMessageKeyDown}
              disabled={isSending}
              maxLength={4000}
              style={{ flex: 1 }}
            />
            <button
              className="create-btn"
              onClick={handleSendMessage}
              disabled={isSending || !messageInput.trim()}
              aria-label="Send message"
            >
              {isSending ? '…' : 'Send'}
            </button>
          </div>
        </section>
      )}

      {/* Runtime health status */}
      <div className="status-grid">
        <section className="card">
          <div className="card-header">
            <span className="card-title">FastAPI Backend</span>
            <span className={`status-badge ${healthStatus}`}>
              <span className="dot" />
              {healthStatus}
            </span>
          </div>
          <div className="detail-list">
            <div className="detail-row">
              <span className="detail-label">Host</span>
              <span className="detail-value">{backendInfo?.host || '127.0.0.1'}</span>
            </div>
            <div className="detail-row">
              <span className="detail-label">Port</span>
              <span className="detail-value">{backendInfo?.port || '—'}</span>
            </div>
            <div className="detail-row">
              <span className="detail-label">PID</span>
              <span className="detail-value">{backendInfo?.pid ?? '—'}</span>
            </div>
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <span className="card-title">Readiness</span>
            <span className={`status-badge ${isReady ? 'ready' : 'not-ready'}`}>
              <span className="dot" />
              {isReady ? 'Ready' : (readyError || 'Not Ready')}
            </span>
          </div>
          <div className="detail-list">
            <div className="detail-row">
              <span className="detail-label">Database</span>
              <span className="detail-value">{readyData?.database || '—'}</span>
            </div>
            <div className="detail-row">
              <span className="detail-label">Schema</span>
              <span className="detail-value">
                {readyData?.schema_version !== undefined ? `v${readyData.schema_version}` : '—'}
              </span>
            </div>
            <div className="detail-row">
              <span className="detail-label">Polling</span>
              <span className="detail-value">{isReady ? 'Settled' : 'Active'}</span>
            </div>
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <span className="card-title">Selection Store</span>
            <span className={`status-badge ${activeWorkspaceId ? 'connected' : 'not-ready'}`}>
              <span className="dot" />
              {activeWorkspaceId ? 'Persisted' : 'None'}
            </span>
          </div>
          <div className="detail-list">
            <div className="detail-row">
              <span className="detail-label">Store</span>
              <span className="detail-value">Zustand/localStorage</span>
            </div>
            <div className="detail-row">
              <span className="detail-label">Last checked</span>
              <span className="detail-value">{lastChecked || '—'}</span>
            </div>
          </div>
        </section>
      </div>

      <footer className="footer">
        Cozy Corner Phase 5 • Message Persistence Shell
      </footer>
    </div>
  );
}
