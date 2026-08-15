/**
 * URL validation utilities for Electron renderer.
 */

export interface RendererUrlValidation {
  valid: boolean;
  origin: string;
  error?: string;
}

/**
 * Validate that the renderer URL is strictly a local loopback HTTP URL.
 * Rejects remote schemes, non-loopback hosts, javascript/data/file protocols.
 */
export function validateRendererUrl(urlStr: string): RendererUrlValidation {
  try {
    const parsed = new URL(urlStr);

    if (parsed.protocol !== 'http:') {
      return { valid: false, origin: '', error: `Invalid protocol: ${parsed.protocol} (strictly http: allowed)` };
    }

    if (parsed.hostname !== '127.0.0.1' && parsed.hostname !== 'localhost') {
      return { valid: false, origin: '', error: `Invalid hostname: ${parsed.hostname} (loopback only)` };
    }

    return { valid: true, origin: parsed.origin };
  } catch (err: any) {
    return { valid: false, origin: '', error: `Malformed URL: ${err.message}` };
  }
}
