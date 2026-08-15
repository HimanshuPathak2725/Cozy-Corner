import { contextBridge, ipcRenderer } from 'electron';

export interface BackendInfo {
  host: string;
  port: number;
  pid: number | null;
  state: string;
}

// Expose safe API bridge to renderer
contextBridge.exposeInMainWorld('electronAPI', {
  /**
   * Returns backend URL (e.g. "http://127.0.0.1:36755") from
   * the actual allocated dynamic sidecar port. Immutable string.
   */
  getBackendUrl: (): Promise<string> => {
    return ipcRenderer.invoke('get-backend-url');
  },

  getBackendInfo: (): Promise<BackendInfo> => {
    return ipcRenderer.invoke('get-backend-info');
  },

  onBackendStatusChange: (callback: (info: BackendInfo) => void) => {
    const subscription = (_event: Electron.IpcRendererEvent, info: BackendInfo) => callback(info);
    ipcRenderer.on('backend-status-updated', subscription);
    return () => {
      ipcRenderer.removeListener('backend-status-updated', subscription);
    };
  },
});
