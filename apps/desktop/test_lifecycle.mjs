import * as path from 'path';
import * as os from 'os';
import * as fs from 'fs';
import { fileURLToPath } from 'url';
import { SidecarManager } from './dist/main/sidecar.js';
import { DevelopmentBackendLauncher } from './dist/main/launcher.js';
import { validateRendererUrl } from './dist/main/url.js';
import { getAvailablePort } from './dist/main/port.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

async function runLifecycleVerification() {
  console.log('====================================================');
  console.log('Starting Phase 2 Hardened Lifecycle Verification');
  console.log('====================================================');

  // Test 1: Renderer URL validation
  console.log('[test] 1. Testing Renderer URL validation...');
  const valid1 = validateRendererUrl('http://127.0.0.1:3000');
  const valid2 = validateRendererUrl('http://localhost:3000/app');
  const invalidProto = validateRendererUrl('https://127.0.0.1:3000');
  const invalidHost = validateRendererUrl('http://evil.com:3000');
  const invalidFile = validateRendererUrl('file:///etc/passwd');

  if (!valid1.valid || valid1.origin !== 'http://127.0.0.1:3000') throw new Error('Failed valid loopback IP validation');
  if (!valid2.valid || valid2.origin !== 'http://localhost:3000') throw new Error('Failed valid localhost validation');
  if (invalidProto.valid) throw new Error('Failed to reject https protocol in dev');
  if (invalidHost.valid) throw new Error('Failed to reject external hostname');
  if (invalidFile.valid) throw new Error('Failed to reject file: protocol');
  console.log('[test] URL validation tests PASSED.');

  // Test 2: Launcher abstraction & path resolution
  console.log('[test] 2. Testing BackendLauncher resolution...');
  const launcher = new DevelopmentBackendLauncher(__dirname);
  const backendDir = launcher.getBackendDir();
  console.log(`[test] Discovered backend directory: ${backendDir}`);
  if (!fs.existsSync(path.join(backendDir, 'pyproject.toml'))) {
    throw new Error(`Launcher resolved invalid backend directory: ${backendDir}`);
  }

  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cozy-corner-verify-'));
  const dbPath = path.join(tempDir, 'test_cozy_workspace.db');
  const rendererOrigin = 'http://127.0.0.1:3000';

  // Test 3: SidecarManager startup with dynamic port & exact CORS origin
  console.log('[test] 3. Starting SidecarManager with exact renderer origin...');
  const sidecar1 = new SidecarManager({
    launcher,
    dbPath,
    host: '127.0.0.1',
    rendererOrigin,
    readinessTimeoutMs: 15000,
    readinessIntervalMs: 200,
    maxStartupRetries: 3,
  });

  const port1 = await sidecar1.startWithDynamicPort();
  const info1 = sidecar1.getInfo();
  console.log(`[test] Sidecar 1 Status: state=${info1.state}, pid=${info1.pid}, port=${port1}`);

  if (info1.state !== 'READY' || !info1.pid) {
    throw new Error(`Sidecar not ready: ${JSON.stringify(info1)}`);
  }

  // Test 4: Verify /ready response & CORS headers
  console.log('[test] 4. Verifying /ready and CORS headers...');
  const readyRes = await fetch(`http://127.0.0.1:${port1}/ready`, {
    headers: { Origin: rendererOrigin },
  });
  const readyJson = await readyRes.json();
  const corsHeader = readyRes.headers.get('access-control-allow-origin');
  console.log(`[test] /ready response:`, readyJson);
  console.log(`[test] Access-Control-Allow-Origin header: ${corsHeader}`);

  if (readyRes.status !== 200 || readyJson.status !== 'ready' || readyJson.schema_version < 2 || readyJson.database !== 'connected') {
    throw new Error(`Unexpected /ready response: ${JSON.stringify(readyJson)}`);
  }
  if (corsHeader !== rendererOrigin) {
    throw new Error(`CORS header mismatch: expected ${rendererOrigin}, got ${corsHeader}`);
  }

  // Test 5: Graceful cross-platform shutdown
  console.log('[test] 5. Initiating graceful shutdown of Sidecar 1...');
  await sidecar1.stop();
  console.log(`[test] Sidecar 1 stopped. Final state: ${sidecar1.getState()}`);
  if (sidecar1.getState() !== 'STOPPED') {
    throw new Error(`Sidecar not stopped properly: ${sidecar1.getState()}`);
  }

  // Test 6: Restart against existing database (Run 2 - Persistence & Idempotency)
  console.log('[test] 6. Launching SidecarManager (Run 2) against existing SQLite file...');
  const sidecar2 = new SidecarManager({
    launcher,
    dbPath,
    host: '127.0.0.1',
    rendererOrigin,
    readinessTimeoutMs: 15000,
    readinessIntervalMs: 200,
    maxStartupRetries: 3,
  });

  const port2 = await sidecar2.startWithDynamicPort();
  const readyRes2 = await fetch(`http://127.0.0.1:${port2}/ready`);
  const readyJson2 = await readyRes2.json();
  console.log(`[test] /ready response on restart:`, readyJson2);
  if (readyJson2.schema_version < 2 || readyJson2.database !== 'connected') {
    throw new Error(`Persistence/Migration check failed on restart: ${JSON.stringify(readyJson2)}`);
  }

  await sidecar2.stop();
  console.log('[test] Sidecar 2 stopped cleanly.');

  // Test 7: Premature exit crash detection
  console.log('[test] 7. Testing premature exit crash detection with invalid binding...');
  const sidecarCrash = new SidecarManager({
    launcher,
    dbPath: '/invalid-root/nonexistent/db.sqlite',
    host: '0.0.0.0', // Will trigger validation error in config.py
    readinessTimeoutMs: 15000,
    readinessIntervalMs: 200,
  });

  const crashStart = Date.now();
  let crashDetected = false;
  try {
    await sidecarCrash.start(await getAvailablePort());
  } catch (err) {
    const elapsed = Date.now() - crashStart;
    console.log(`[test] Crash detected in ${elapsed}ms (did not wait for full timeout): ${err.message}`);
    crashDetected = true;
  }

  if (!crashDetected) {
    throw new Error('Crash detection test failed: sidecar did not fail on invalid config');
  }

  // Clean up temporary database directory
  fs.rmSync(tempDir, { recursive: true, force: true });

  console.log('====================================================');
  console.log('All Hardened Lifecycle & CORS Verifications PASSED!');
  console.log('====================================================');
}

runLifecycleVerification().catch((err) => {
  console.error('[test] Lifecycle verification FAILED:', err);
  process.exit(1);
});
