/**
 * API client for Cozy Corner backend.
 * Makes raw fetch calls against window.electronAPI.getBackendUrl().
 * Types are sourced exclusively from generated @cozy-corner/api-contracts.
 */

import type { components } from '@cozy-corner/api-contracts/src/types';

export type WorkspaceResponse = components['schemas']['WorkspaceResponse'];
export type WorkspaceCreate = components['schemas']['WorkspaceCreate'];

/** Resolve base URL: uses Electron sidecar URL when available, falls back to env for web dev. */
async function getBaseUrl(): Promise<string> {
  if (typeof window !== 'undefined' && window.electronAPI?.getBackendUrl) {
    const url = await window.electronAPI.getBackendUrl();
    if (url) return url.replace(/\/$/, '');
  }
  const envUrl = process.env.NEXT_PUBLIC_BACKEND_URL;
  if (envUrl) return envUrl.replace(/\/$/, '');
  // For Next.js standalone dev without Electron
  return 'http://127.0.0.1:8000';
}

export async function listWorkspaces(): Promise<WorkspaceResponse[]> {
  const base = await getBaseUrl();
  const res = await fetch(`${base}/api/v1/workspaces`);
  if (!res.ok) {
    throw new Error(`GET /api/v1/workspaces failed: HTTP ${res.status}`);
  }
  return res.json() as Promise<WorkspaceResponse[]>;
}

export async function createWorkspace(name: string): Promise<WorkspaceResponse> {
  const base = await getBaseUrl();
  const body: WorkspaceCreate = { name };
  const res = await fetch(`${base}/api/v1/workspaces`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`POST /api/v1/workspaces failed: HTTP ${res.status} ${text}`);
  }
  return res.json() as Promise<WorkspaceResponse>;
}
