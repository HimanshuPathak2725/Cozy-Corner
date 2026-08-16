/**
 * Workspace selection Zustand store.
 *
 * Invariant: Stores ONLY selection IDs. Does NOT store server state,
 * workspace lists, conversation lists, or API response data.
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface WorkspaceState {
  activeWorkspaceId: string | null;
  activeConversationId: string | null;
  setActiveWorkspaceId: (id: string | null) => void;
  setActiveConversationId: (id: string | null) => void;
}

export const useWorkspaceStore = create<WorkspaceState>()(
  persist(
    (set) => ({
      activeWorkspaceId: null,
      activeConversationId: null,
      setActiveWorkspaceId: (id) => set((state) => ({
        activeWorkspaceId: id,
        activeConversationId: state.activeWorkspaceId === id ? state.activeConversationId : null,
      })),
      setActiveConversationId: (id) => set({ activeConversationId: id }),
    }),
    {
      name: 'cozy-corner-workspace',
      partialize: (state) => ({
        activeWorkspaceId: state.activeWorkspaceId,
        activeConversationId: state.activeConversationId,
      }),
    }
  )
);
