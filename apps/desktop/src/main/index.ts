import { app, BrowserWindow, ipcMain } from 'electron';
import * as path from 'path';
import { DevelopmentBackendLauncher } from './launcher';
import { SidecarManager } from './sidecar';
import { validateRendererUrl } from './url';

let mainWindow: BrowserWindow | null = null;
let sidecarManager: SidecarManager | null = null;
let isQuitting = false;

// IPC handler: returns allocated backend URL (immutable after startup)
ipcMain.handle('get-backend-url', () => {
  if (sidecarManager) {
    const info = sidecarManager.getInfo();
    return `http://${info.host}:${info.port}`;
  }
  return '';
});

// IPC handler: full backend info for diagnostic UI
ipcMain.handle('get-backend-info', () => {
  if (sidecarManager) {
    return sidecarManager.getInfo();
  }
  return {
    host: '127.0.0.1',
    port: 0,
    pid: null,
    state: 'STOPPED',
  };
});

async function createWindow(rendererUrl: string): Promise<void> {
  const preloadPath = path.join(__dirname, '..', 'preload', 'index.js');

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    title: 'Cozy Corner',
    backgroundColor: '#0f141c',
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      preload: preloadPath,
    },
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  console.log(`[desktop] Loading Next.js renderer from ${rendererUrl}...`);
  await mainWindow.loadURL(rendererUrl);
}

async function bootstrap(): Promise<void> {
  try {
    console.log('[desktop] Starting Cozy Corner Desktop Shell...');

    // 1. Validate renderer URL and determine exact renderer origin
    const rendererPort = process.env.PORT || '3000';
    const rawRendererUrl = process.env.RENDERER_URL || `http://127.0.0.1:${rendererPort}`;
    const urlValidation = validateRendererUrl(rawRendererUrl);

    if (!urlValidation.valid) {
      throw new Error(`Renderer URL validation failed: ${urlValidation.error}`);
    }

    const rendererUrl = rawRendererUrl;
    const rendererOrigin = urlValidation.origin;
    console.log(`[desktop] Validated renderer URL: ${rendererUrl} (Origin: ${rendererOrigin})`);

    // 2. Resolve database path in OS user-data directory
    const userDataPath = app.getPath('userData');
    const dbPath = path.join(userDataPath, 'cozy_workspace.db');
    console.log(`[desktop] User data directory: ${userDataPath}`);
    console.log(`[desktop] Target SQLite database: ${dbPath}`);

    // 3. Initialize launcher and sidecar manager
    const launcher = new DevelopmentBackendLauncher(__dirname);
    console.log(`[desktop] Backend directory discovered: ${launcher.getBackendDir()}`);

    sidecarManager = new SidecarManager({
      launcher,
      dbPath,
      host: '127.0.0.1',
      rendererOrigin,
      readinessTimeoutMs: 15000,
      readinessIntervalMs: 200,
      maxStartupRetries: 3,
    });

    // 4. Start sidecar with dynamic port allocation and bounded retry
    const backendPort = await sidecarManager.startWithDynamicPort();
    console.log(`[desktop] Backend sidecar started and ready on port: ${backendPort}`);

    // 5. Create renderer window only after /ready returns HTTP 200
    await createWindow(rendererUrl);

  } catch (error) {
    console.error('[desktop] Fatal error during startup sequence:', error);
    // Delegate to before-quit for single-ownership shutdown
    app.quit();
  }
}

// App lifecycle
app.whenReady().then(bootstrap);

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('before-quit', async (event) => {
  if (!isQuitting) {
    isQuitting = true;
    if (sidecarManager) {
      event.preventDefault();
      console.log('[desktop] Application quitting: ensuring backend process is terminated...');
      try {
        await sidecarManager.stop();
      } catch (err) {
        console.error('[desktop] Error during sidecar stop:', err);
      } finally {
        app.exit(0);
      }
    }
  }
});
