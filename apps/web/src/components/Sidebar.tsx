'use client';

import { useEffect, useRef, useState } from 'react';
import {
  createConversation,
  createWorkspace,
  listConversations,
  listWorkspaces,
} from '@/lib/api';
import type { ConversationResponse, WorkspaceResponse } from '@/lib/api';
import { useWorkspaceStore } from '@/stores/workspace';

type ConversationsByWorkspace = Record<string, ConversationResponse[]>;

export function Sidebar() {
  const [workspaces, setWorkspaces] = useState<WorkspaceResponse[]>([]);
  const [conversationsByWorkspace, setConversationsByWorkspace] = useState<ConversationsByWorkspace>({});
  const [newName, setNewName] = useState('');
  const [newConversationTitle, setNewConversationTitle] = useState('');
  const [isCreatingWorkspace, setIsCreatingWorkspace] = useState(false);
  const [isCreatingConversation, setIsCreatingConversation] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const {
    activeWorkspaceId,
    activeConversationId,
    setActiveWorkspaceId,
    setActiveConversationId,
  } = useWorkspaceStore();
  const workspaceInputRef = useRef<HTMLInputElement>(null);
  const conversationInputRef = useRef<HTMLInputElement>(null);

  const loadWorkspaces = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const list = await listWorkspaces();
      setWorkspaces(list);

      const conversationEntries = await Promise.all(
        list.map(async (workspace) => [workspace.id, await listConversations(workspace.id)] as const)
      );
      setConversationsByWorkspace(Object.fromEntries(conversationEntries));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load workspaces');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadWorkspaces();
  }, []);

  useEffect(() => {
    if (isLoading || !activeConversationId) return;

    const activeWorkspaceConversations = activeWorkspaceId
      ? conversationsByWorkspace[activeWorkspaceId] ?? []
      : [];
    const conversationBelongsToWorkspace = activeWorkspaceConversations.some(
      (conversation) => conversation.id === activeConversationId
    );

    if (!conversationBelongsToWorkspace) {
      setActiveConversationId(null);
    }
  }, [activeConversationId, activeWorkspaceId, conversationsByWorkspace, isLoading, setActiveConversationId]);

  const handleCreateWorkspace = async () => {
    const name = newName.trim();
    if (!name) return;

    setIsCreatingWorkspace(true);
    setError(null);
    try {
      const created = await createWorkspace(name);
      setWorkspaces((prev) => [...prev, created]);
      setConversationsByWorkspace((prev) => ({ ...prev, [created.id]: [] }));
      setActiveWorkspaceId(created.id);
      setNewName('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create workspace');
    } finally {
      setIsCreatingWorkspace(false);
      workspaceInputRef.current?.focus();
    }
  };

  const handleCreateConversation = async () => {
    const title = newConversationTitle.trim();
    if (!title || !activeWorkspaceId) return;

    setIsCreatingConversation(true);
    setError(null);
    try {
      const created = await createConversation(activeWorkspaceId, title);
      setConversationsByWorkspace((prev) => ({
        ...prev,
        [activeWorkspaceId]: [...(prev[activeWorkspaceId] ?? []), created],
      }));
      setActiveConversationId(created.id);
      setNewConversationTitle('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create conversation');
    } finally {
      setIsCreatingConversation(false);
      conversationInputRef.current?.focus();
    }
  };

  const handleWorkspaceKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handleCreateWorkspace();
  };

  const handleConversationKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handleCreateConversation();
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <h2 className="sidebar-title">Workspaces</h2>
      </div>

      <nav className="workspace-list" role="list">
        {isLoading ? (
          <div className="workspace-list-placeholder">Loading...</div>
        ) : workspaces.length === 0 ? (
          <div className="workspace-list-placeholder">No workspaces yet</div>
        ) : (
          workspaces.map((ws) => {
            const conversations = conversationsByWorkspace[ws.id] ?? [];
            const isWorkspaceActive = activeWorkspaceId === ws.id;

            return (
              <div key={ws.id} className="workspace-group" role="listitem">
                <button
                  className={`workspace-item ${isWorkspaceActive ? 'workspace-item--active' : ''}`}
                  onClick={() => setActiveWorkspaceId(ws.id)}
                  title={ws.name}
                >
                  <span className="workspace-item-icon">
                    {ws.name.charAt(0).toUpperCase()}
                  </span>
                  <span className="workspace-item-name">{ws.name}</span>
                </button>

                <div className="conversation-list" role="list" aria-label={`${ws.name} conversations`}>
                  {conversations.length === 0 ? (
                    <div className="conversation-empty">No conversations</div>
                  ) : (
                    conversations.map((conversation) => (
                      <button
                        key={conversation.id}
                        role="listitem"
                        className={`conversation-item ${
                          activeConversationId === conversation.id ? 'conversation-item--active' : ''
                        }`}
                        onClick={() => {
                          setActiveWorkspaceId(ws.id);
                          setActiveConversationId(conversation.id);
                        }}
                        title={conversation.title}
                      >
                        <span className="conversation-item-dot" />
                        <span className="conversation-item-title">{conversation.title}</span>
                      </button>
                    ))
                  )}
                </div>
              </div>
            );
          })
        )}
      </nav>

      <div className="sidebar-create">
        {error && <p className="sidebar-error">{error}</p>}

        <div className="create-section">
          <div className="create-row">
            <input
              ref={conversationInputRef}
              id="new-conversation-title"
              type="text"
              className="create-input"
              placeholder="New conversation"
              value={newConversationTitle}
              onChange={(e) => setNewConversationTitle(e.target.value)}
              onKeyDown={handleConversationKeyDown}
              disabled={isCreatingConversation || !activeWorkspaceId}
              maxLength={120}
            />
            <button
              id="create-conversation-btn"
              className="create-btn"
              onClick={handleCreateConversation}
              disabled={isCreatingConversation || !activeWorkspaceId || !newConversationTitle.trim()}
              aria-label="Create conversation"
            >
              {isCreatingConversation ? '...' : '+'}
            </button>
          </div>
        </div>

        <div className="create-section">
          <div className="create-row">
            <input
              ref={workspaceInputRef}
              id="new-workspace-name"
              type="text"
              className="create-input"
              placeholder="New workspace name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={handleWorkspaceKeyDown}
              disabled={isCreatingWorkspace}
              maxLength={120}
            />
            <button
              id="create-workspace-btn"
              className="create-btn"
              onClick={handleCreateWorkspace}
              disabled={isCreatingWorkspace || !newName.trim()}
              aria-label="Create workspace"
            >
              {isCreatingWorkspace ? '...' : '+'}
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
