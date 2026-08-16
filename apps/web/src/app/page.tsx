'use client';

import { useEffect, useRef, useState } from 'react';
import { getBaseUrl } from '@/lib/api';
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

  const { activeWorkspaceId, activeConversationId } = useWorkspaceStore();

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
          <span className="phase-pill">Phase 4 Conversation Shell</span>
        </div>
      </header>

      {/* Active workspace display */}
      <section className="active-workspace-panel">
        <h2>Active Selection</h2>
        {activeWorkspaceId ? (
          <>
            <p className="active-workspace-name">
              {/* Name is in the sidebar; show ID as confirmation */}
              Workspace selected
            </p>
            <p className="active-workspace-id">{activeWorkspaceId}</p>
            <p className="active-workspace-id">
              Conversation: {activeConversationId ?? 'None selected'}
            </p>
          </>
        ) : (
          <p className="no-workspace-hint">Select or create a workspace in the sidebar.</p>
        )}
      </section>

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
        Cozy Corner Phase 3 • Workspace Persistence
      </footer>
    </div>
  );
}
