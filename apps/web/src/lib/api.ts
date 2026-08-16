/**
 * API client for Cozy Corner backend.
 * Makes raw fetch calls against window.electronAPI.getBackendUrl().
 * Types are sourced exclusively from generated @cozy-corner/api-contracts.
 */

import type { components } from '@cozy-corner/api-contracts/src/types';

export type WorkspaceResponse = components['schemas']['WorkspaceResponse'];
export type WorkspaceCreate = components['schemas']['WorkspaceCreate'];
export type ConversationResponse = components['schemas']['ConversationResponse'];
export type ConversationCreate = components['schemas']['ConversationCreate'];
export type MessageResponse = components['schemas']['MessageResponse'];
export type MessageCreate = components['schemas']['MessageCreate'];

/** Resolve base URL from Electron IPC or explicit NEXT_PUBLIC_BACKEND_URL. Never falls back silently. */
export async function getBaseUrl(): Promise<string> {
  if (typeof window !== 'undefined' && window.electronAPI?.getBackendUrl) {
    const url = await window.electronAPI.getBackendUrl();
    if (url) return url.replace(/\/$/, '');
  }
  const envUrl = process.env.NEXT_PUBLIC_BACKEND_URL;
  if (envUrl) return envUrl.replace(/\/$/, '');
  throw new Error(
    'Backend URL unavailable: Electron IPC did not provide a URL and NEXT_PUBLIC_BACKEND_URL is not set'
  );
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

export async function listConversations(workspaceId: string): Promise<ConversationResponse[]> {
  const base = await getBaseUrl();
  const res = await fetch(`${base}/api/v1/workspaces/${workspaceId}/conversations`);
  if (!res.ok) {
    throw new Error(`GET /api/v1/workspaces/${workspaceId}/conversations failed: HTTP ${res.status}`);
  }
  return res.json() as Promise<ConversationResponse[]>;
}

export async function createConversation(workspaceId: string, title: string): Promise<ConversationResponse> {
  const base = await getBaseUrl();
  const body: ConversationCreate = { title };
  const res = await fetch(`${base}/api/v1/workspaces/${workspaceId}/conversations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`POST /api/v1/workspaces/${workspaceId}/conversations failed: HTTP ${res.status} ${text}`);
  }
  return res.json() as Promise<ConversationResponse>;
}

export async function listMessages(
  workspaceId: string,
  conversationId: string
): Promise<MessageResponse[]> {
  const base = await getBaseUrl();
  const res = await fetch(
    `${base}/api/v1/workspaces/${workspaceId}/conversations/${conversationId}/messages`
  );
  if (!res.ok) {
    throw new Error(
      `GET /api/v1/workspaces/${workspaceId}/conversations/${conversationId}/messages failed: HTTP ${res.status}`
    );
  }
  return res.json() as Promise<MessageResponse[]>;
}

export async function createMessage(
  workspaceId: string,
  conversationId: string,
  role: MessageCreate['role'],
  content: string
): Promise<MessageResponse> {
  const base = await getBaseUrl();
  const body: MessageCreate = { role, content };
  const res = await fetch(
    `${base}/api/v1/workspaces/${workspaceId}/conversations/${conversationId}/messages`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }
  );
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(
      `POST /api/v1/workspaces/${workspaceId}/conversations/${conversationId}/messages failed: HTTP ${res.status} ${text}`
    );
  }
  return res.json() as Promise<MessageResponse>;
}
