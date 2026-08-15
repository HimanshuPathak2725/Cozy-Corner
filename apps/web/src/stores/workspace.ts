/**
 * Workspace Zustand store.
 *
 * Invariant: Stores ONLY activeWorkspaceId. Does NOT store server state,
 * workspace lists, or API response data. Those are always fetched from the backend.
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface WorkspaceState {
  activeWorkspaceId: string | null;
  setActiveWorkspaceId: (id: string | null) => void;
}

export const useWorkspaceStore = create<WorkspaceState>()(
  persist(
    (set) => ({
      activeWorkspaceId: null,
      setActiveWorkspaceId: (id) => set({ activeWorkspaceId: id }),
    }),
    {
      name: 'cozy-corner-workspace',
      // Persist only activeWorkspaceId
      partialize: (state) => ({ activeWorkspaceId: state.activeWorkspaceId }),
    }
  )
);
