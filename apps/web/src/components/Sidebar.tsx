'use client';

import { useEffect, useRef, useState } from 'react';
import { listWorkspaces, createWorkspace, WorkspaceResponse } from '@/lib/api';
import { useWorkspaceStore } from '@/stores/workspace';

export function Sidebar() {
  const [workspaces, setWorkspaces] = useState<WorkspaceResponse[]>([]);
  const [newName, setNewName] = useState('');
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const { activeWorkspaceId, setActiveWorkspaceId } = useWorkspaceStore();
  const inputRef = useRef<HTMLInputElement>(null);

  const loadWorkspaces = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const list = await listWorkspaces();
      setWorkspaces(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load workspaces');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadWorkspaces();
  }, []);

  const handleCreate = async () => {
    const name = newName.trim();
    if (!name) return;

    setIsCreating(true);
    setError(null);
    try {
      const created = await createWorkspace(name);
      setWorkspaces((prev) => [...prev, created]);
      setActiveWorkspaceId(created.id);
      setNewName('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create workspace');
    } finally {
      setIsCreating(false);
      inputRef.current?.focus();
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handleCreate();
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
          workspaces.map((ws) => (
            <button
              key={ws.id}
              role="listitem"
              className={`workspace-item ${activeWorkspaceId === ws.id ? 'workspace-item--active' : ''}`}
              onClick={() => setActiveWorkspaceId(ws.id)}
              title={ws.name}
            >
              <span className="workspace-item-icon">
                {ws.name.charAt(0).toUpperCase()}
              </span>
              <span className="workspace-item-name">{ws.name}</span>
            </button>
          ))
        )}
      </nav>

      <div className="sidebar-create">
        {error && <p className="sidebar-error">{error}</p>}
        <div className="create-row">
          <input
            ref={inputRef}
            id="new-workspace-name"
            type="text"
            className="create-input"
            placeholder="New workspace name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isCreating}
            maxLength={120}
          />
          <button
            id="create-workspace-btn"
            className="create-btn"
            onClick={handleCreate}
            disabled={isCreating || !newName.trim()}
            aria-label="Create workspace"
          >
            {isCreating ? '...' : '+'}
          </button>
        </div>
      </div>
    </aside>
  );
}
