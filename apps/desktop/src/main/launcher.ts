import * as fs from 'fs';
import * as path from 'path';

export interface LaunchConfig {
  host: string;
  port: number;
  dbPath: string;
  rendererOrigin?: string;
}

export interface BackendLaunchSpec {
  command: string;
  args: string[];
  cwd: string;
  env: NodeJS.ProcessEnv;
}

/**
 * Strategy interface separating backend executable resolution from process supervision.
 */
export interface BackendLauncher {
  resolveLaunchSpec(config: LaunchConfig): Promise<BackendLaunchSpec> | BackendLaunchSpec;
}

/**
 * Locate the apps/backend directory by traversing ancestors from a starting directory.
 * Avoids fragile hardcoded relative path depth assumptions.
 */
export function findBackendDirectory(startDir: string): string {
  let current = path.resolve(startDir);
  const root = path.parse(current).root;

  while (current !== root) {
    const candidateDirect = path.join(current, 'apps', 'backend');
    if (fs.existsSync(path.join(candidateDirect, 'pyproject.toml'))) {
      return candidateDirect;
    }
    if (fs.existsSync(path.join(current, 'pyproject.toml')) && path.basename(current) === 'backend') {
      return current;
    }
    current = path.dirname(current);
  }

  throw new Error(`Could not locate apps/backend directory starting from: ${startDir}`);
}

/**
 * Development backend launcher using local uv-managed Python environment.
 */
export class DevelopmentBackendLauncher implements BackendLauncher {
  private backendDir: string;

  constructor(baseDir?: string) {
    this.backendDir = findBackendDirectory(baseDir || __dirname);
  }

  public getBackendDir(): string {
    return this.backendDir;
  }

  public resolveLaunchSpec(config: LaunchConfig): BackendLaunchSpec {
    const args = [
      'run',
      'python',
      '-m',
      'app.main',
      '--host',
      config.host,
      '--port',
      config.port.toString(),
      '--db-path',
      config.dbPath,
    ];

    if (config.rendererOrigin) {
      args.push('--renderer-origin', config.rendererOrigin);
    }

    const env: NodeJS.ProcessEnv = {
      ...process.env,
      COZY_BACKEND_HOST: config.host,
      COZY_BACKEND_PORT: config.port.toString(),
      COZY_CORNER_DATABASE_PATH: config.dbPath,
      ...(config.rendererOrigin ? { COZY_RENDERER_ORIGIN: config.rendererOrigin } : {}),
    };

    return {
      command: 'uv',
      args,
      cwd: this.backendDir,
      env,
    };
  }
}
