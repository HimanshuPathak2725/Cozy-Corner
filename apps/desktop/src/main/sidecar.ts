import { ChildProcess, exec, spawn } from 'child_process';
import * as http from 'http';
import { BackendLauncher, DevelopmentBackendLauncher } from './launcher';
import { getAvailablePort } from './port';

export type SidecarState = 'STOPPED' | 'STARTING' | 'READY' | 'SHUTTING_DOWN';

export interface SidecarOptions {
  launcher?: BackendLauncher;
  dbPath: string;
  host?: string;
  rendererOrigin?: string;
  readinessTimeoutMs?: number;
  readinessIntervalMs?: number;
  maxStartupRetries?: number;
}

export interface BackendInfo {
  host: string;
  port: number;
  pid: number | null;
  state: SidecarState;
}

export class SidecarManager {
  private launcher: BackendLauncher;
  private process: ChildProcess | null = null;
  private state: SidecarState = 'STOPPED';
  private host: string = '127.0.0.1';
  private port: number = 0;
  private dbPath: string = '';
  private rendererOrigin: string = '';
  private prematureExitError: Error | null = null;
  private maxStartupRetries: number;
  private readinessTimeoutMs: number;
  private readinessIntervalMs: number;

  constructor(options: SidecarOptions) {
    this.launcher = options.launcher || new DevelopmentBackendLauncher();
    this.host = options.host || '127.0.0.1';
    this.dbPath = options.dbPath;
    this.rendererOrigin = options.rendererOrigin || '';
    this.readinessTimeoutMs = options.readinessTimeoutMs || 15000;
    this.readinessIntervalMs = options.readinessIntervalMs || 200;
    this.maxStartupRetries = options.maxStartupRetries || 3;
  }

  public getState(): SidecarState {
    return this.state;
  }

  public getInfo(): BackendInfo {
    return {
      host: this.host,
      port: this.port,
      pid: this.process?.pid ?? null,
      state: this.state,
    };
  }

  /**
   * Start the FastAPI sidecar with automatic dynamic port allocation and bounded retry on port collision.
   */
  public async startWithDynamicPort(): Promise<number> {
    let lastError: Error | null = null;

    for (let attempt = 1; attempt <= this.maxStartupRetries; attempt++) {
      const port = await getAvailablePort();
      console.log(`[desktop] Attempt ${attempt}/${this.maxStartupRetries}: Allocated port ${port}`);

      try {
        await this.start(port);
        return port;
      } catch (err: any) {
        lastError = err;
        console.warn(`[desktop] Startup attempt ${attempt} failed: ${err.message}`);

        // If it's a known non-retryable error (e.g. invalid host or config rejection), fail immediately
        if (err.message && (err.message.includes('strictly forbidden') || err.message.includes('must bind only to loopback'))) {
          throw err;
        }

        // Clean up before next retry
        await this.stop();

        if (attempt === this.maxStartupRetries) {
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 300));
      }
    }

    throw new Error(`Failed to start backend after ${this.maxStartupRetries} attempts: ${lastError?.message}`);
  }

  /**
   * Start the FastAPI sidecar process on a specific port.
   */
  public async start(port: number): Promise<void> {
    if (this.state !== 'STOPPED') {
      throw new Error(`Cannot start sidecar from state: ${this.state}`);
    }

    this.port = port;
    this.state = 'STARTING';
    this.prematureExitError = null;

    const startTime = Date.now();
    console.log(`[desktop] Launching FastAPI sidecar on ${this.host}:${this.port}...`);
    console.log(`[desktop] Target SQLite database: ${this.dbPath}`);
    if (this.rendererOrigin) {
      console.log(`[desktop] Allowed renderer origin: ${this.rendererOrigin}`);
    }

    const launchSpec = await this.launcher.resolveLaunchSpec({
      host: this.host,
      port: this.port,
      dbPath: this.dbPath,
      rendererOrigin: this.rendererOrigin,
    });

    try {
      this.process = spawn(launchSpec.command, launchSpec.args, {
        cwd: launchSpec.cwd,
        env: launchSpec.env,
        stdio: ['ignore', 'pipe', 'pipe'],
      });
    } catch (spawnError) {
      this.state = 'STOPPED';
      console.error('[desktop] Failed to spawn sidecar process:', spawnError);
      throw spawnError;
    }

    console.log(`[desktop] Sidecar process spawned with PID: ${this.process.pid}`);

    // Stream logs
    this.process.stdout?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim();
      if (text) {
        console.log(text);
      }
    });

    this.process.stderr?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim();
      if (text) {
        console.error(text);
      }
    });

    this.process.on('error', (err: Error) => {
      console.error(`[desktop] Sidecar process error: ${err.message}`);
      this.prematureExitError = err;
    });

    this.process.on('exit', (code: number | null, signal: string | null) => {
      console.log(`[desktop] Sidecar process exited with code=${code}, signal=${signal}`);
      if (this.state === 'STARTING') {
        this.prematureExitError = new Error(`FastAPI sidecar exited prematurely with code ${code} (${signal})`);
      }
      this.process = null;
      this.state = 'STOPPED';
    });

    // Poll for readiness
    try {
      await this.pollReadiness(this.readinessTimeoutMs, this.readinessIntervalMs);
      this.state = 'READY';
      const durationMs = Date.now() - startTime;
      console.log(`[desktop] Sidecar is READY on ${this.host}:${this.port} (Startup took ${durationMs}ms)`);
    } catch (readinessError) {
      console.error(`[desktop] Sidecar failed to become ready: ${readinessError}`);
      await this.stop();
      throw readinessError;
    }
  }

  /**
   * Poll GET /ready until HTTP 200 or timeout/process exit.
   */
  private async pollReadiness(timeoutMs: number, intervalMs: number): Promise<void> {
    const deadline = Date.now() + timeoutMs;

    while (Date.now() < deadline) {
      if (this.prematureExitError) {
        throw this.prematureExitError;
      }
      if (!this.process) {
        throw new Error('Sidecar process is no longer running');
      }

      const isReady = await this.checkReadyEndpoint();
      if (isReady) {
        return;
      }

      await new Promise((resolve) => setTimeout(resolve, intervalMs));
    }

    throw new Error(`Timed out waiting for sidecar /ready after ${timeoutMs}ms`);
  }

  private checkReadyEndpoint(): Promise<boolean> {
    return new Promise((resolve) => {
      const req = http.get(
        `http://${this.host}:${this.port}/ready`,
        { timeout: 1000 },
        (res) => {
          if (res.statusCode === 200) {
            let body = '';
            res.on('data', (chunk) => (body += chunk));
            res.on('end', () => {
              try {
                const parsed = JSON.parse(body);
                resolve(parsed.status === 'ready' && parsed.database === 'connected');
              } catch {
                resolve(false);
              }
            });
          } else {
            resolve(false);
          }
        }
      );

      req.on('error', () => {
        resolve(false);
      });

      req.on('timeout', () => {
        req.destroy();
        resolve(false);
      });
    });
  }

  /**
   * Cross-platform graceful process tree termination.
   * On Windows: Uses taskkill /pid <PID> /T to terminate entire process tree.
   * On Unix: Sends SIGTERM to process group, waiting bounded time before SIGKILL fallback.
   */
  public async stop(timeoutMs: number = 5000): Promise<void> {
    if (this.state === 'SHUTTING_DOWN' || this.state === 'STOPPED') {
      return;
    }

    this.state = 'SHUTTING_DOWN';
    console.log('[desktop] Initiating graceful sidecar shutdown...');

    if (!this.process || !this.process.pid) {
      this.state = 'STOPPED';
      return;
    }

    const pid = this.process.pid;
    const child = this.process;
    const isWindows = process.platform === 'win32';

    await new Promise<void>((resolve) => {
      let isSettled = false;

      const finish = () => {
        if (!isSettled) {
          isSettled = true;
          this.process = null;
          this.state = 'STOPPED';
          resolve();
        }
      };

      child.once('exit', () => {
        console.log('[desktop] Sidecar terminated cleanly.');
        finish();
      });

      // 1. Initial graceful termination attempt
      try {
        if (isWindows) {
          // On Windows, taskkill /T initiates termination down the process tree
          exec(`taskkill /pid ${pid} /T`, (err) => {
            if (err) {
              // Process might have already exited
              finish();
            }
          });
        } else {
          child.kill('SIGTERM');
        }
      } catch (err) {
        console.error('[desktop] Error initiating graceful shutdown:', err);
      }

      // 2. Bounded timeout fallback
      const timer = setTimeout(() => {
        if (!isSettled) {
          console.warn(`[desktop] Sidecar did not exit within ${timeoutMs}ms. Forcing process termination...`);
          try {
            if (isWindows) {
              exec(`taskkill /pid ${pid} /T /F`, () => {
                finish();
              });
            } else {
              child.kill('SIGKILL');
              finish();
            }
          } catch (killErr) {
            console.error('[desktop] Error forcing termination:', killErr);
            finish();
          }
        }
      }, timeoutMs);

      child.once('exit', () => {
        clearTimeout(timer);
      });
    });

    console.log('[desktop] Sidecar shutdown sequence complete.');
  }
}
