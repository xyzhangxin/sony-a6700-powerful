import {fail} from '../contracts/http';

export const CAMERA_SAMPLE_RATE = 24000;
export const CAMERA_CHANNELS = 1;
export const CAMERA_BIT_DEPTH = 16;
export const CAMERA_MAX_FRAMES = 48000; // 2000ms @ 24kHz
export const MAX_WAV_INPUT_BYTES = 131072;
export const MAX_SLOT_NAME_UTF8_BYTES = 255;

export interface CanonicalWav {
  canonical: Uint8Array;
  bytes: number;
  durationMs: number;
  sampleRate: number;
  channels: number;
  bitDepth: number;
}

export function decodeBase64Strict(encoded: string, maxDecodedBytes: number): Uint8Array {
  if (typeof encoded !== 'string' || !encoded.length || encoded.length % 4 !== 0) {
    fail(400, 'invalid_wav');
  }
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(encoded)) fail(400, 'invalid_wav');
  const padding = encoded.endsWith('==') ? 2 : encoded.endsWith('=') ? 1 : 0;
  const expected = (encoded.length / 4) * 3 - padding;
  if (expected < 46 || expected > maxDecodedBytes) fail(400, 'invalid_wav');
  let binary: string;
  try {
    binary = atob(encoded);
  } catch {
    fail(400, 'invalid_wav');
  }
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

function ascii(bytes: Uint8Array, offset: number, length: number): string {
  let result = '';
  for (let i = 0; i < length; i++) result += String.fromCharCode(bytes[offset + i]);
  return result;
}

function buildCanonicalWav(pcm: Uint8Array): Uint8Array {
  const out = new Uint8Array(44 + pcm.byteLength);
  const view = new DataView(out.buffer);
  out.set([0x52, 0x49, 0x46, 0x46], 0); // RIFF
  view.setUint32(4, 36 + pcm.byteLength, true);
  out.set([0x57, 0x41, 0x56, 0x45], 8); // WAVE
  out.set([0x66, 0x6d, 0x74, 0x20], 12); // fmt
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, CAMERA_CHANNELS, true);
  view.setUint32(24, CAMERA_SAMPLE_RATE, true);
  view.setUint32(28, CAMERA_SAMPLE_RATE * CAMERA_CHANNELS * (CAMERA_BIT_DEPTH / 8), true);
  view.setUint16(32, CAMERA_CHANNELS * (CAMERA_BIT_DEPTH / 8), true);
  view.setUint16(34, CAMERA_BIT_DEPTH, true);
  out.set([0x64, 0x61, 0x74, 0x61], 36); // data
  view.setUint32(40, pcm.byteLength, true);
  out.set(pcm, 44);
  return out;
}

export function validateAndCanonicalizeWav(raw: Uint8Array): CanonicalWav {
  if (raw.byteLength < 46 || raw.byteLength > MAX_WAV_INPUT_BYTES) fail(400, 'invalid_wav');
  if (ascii(raw, 0, 4) !== 'RIFF' || ascii(raw, 8, 4) !== 'WAVE') fail(400, 'invalid_wav');
  const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const riffSize = view.getUint32(4, true);
  if (riffSize + 8 > raw.byteLength || riffSize < 38) fail(400, 'invalid_wav');
  const limit = riffSize + 8;

  let hasFmt = false;
  let pcmSlice: Uint8Array | null = null;
  let offset = 12;
  let chunks = 0;

  while (offset + 8 <= limit) {
    if (++chunks > 64) fail(400, 'invalid_wav');
    const id = ascii(raw, offset, 4);
    const size = view.getUint32(offset + 4, true);
    const bodyStart = offset + 8;
    const bodyEnd = bodyStart + size;
    if (bodyEnd > limit) fail(400, 'invalid_wav');
    if (id === 'fmt ') {
      if (hasFmt || size < 16) fail(400, 'invalid_wav');
      const format = view.getUint16(bodyStart, true);
      const channels = view.getUint16(bodyStart + 2, true);
      const sampleRate = view.getUint32(bodyStart + 4, true);
      const byteRate = view.getUint32(bodyStart + 8, true);
      const blockAlign = view.getUint16(bodyStart + 12, true);
      const bitsPerSample = view.getUint16(bodyStart + 14, true);
      if (
        format !== 1 ||
        channels !== CAMERA_CHANNELS ||
        sampleRate !== CAMERA_SAMPLE_RATE ||
        bitsPerSample !== CAMERA_BIT_DEPTH ||
        blockAlign !== 2 ||
        byteRate !== CAMERA_SAMPLE_RATE * 2
      ) {
        fail(400, 'unsupported_wav_format');
      }
      hasFmt = true;
    } else if (id === 'data') {
      if (pcmSlice !== null) fail(400, 'invalid_wav');
      pcmSlice = raw.subarray(bodyStart, bodyEnd);
    }
    offset = bodyEnd + (size & 1);
  }

  if (!hasFmt || pcmSlice === null || pcmSlice.byteLength < 2 || pcmSlice.byteLength % 2 !== 0) {
    fail(400, 'invalid_wav');
  }
  const frames = pcmSlice.byteLength / 2;
  if (frames < 1 || frames > CAMERA_MAX_FRAMES) fail(400, 'wav_duration_exceeded');

  const pcmView = new DataView(pcmSlice.buffer, pcmSlice.byteOffset, pcmSlice.byteLength);
  let hasSignal = false;
  for (let i = 0; i < frames; i++) {
    if (pcmView.getInt16(i * 2, true) !== 0) {
      hasSignal = true;
      break;
    }
  }
  if (!hasSignal) fail(400, 'silent_wav');

  const canonical = buildCanonicalWav(pcmSlice);
  const durationMs = Math.max(1, Math.min(2000, Math.round((frames * 1000) / CAMERA_SAMPLE_RATE)));
  return {
    canonical,
    bytes: canonical.byteLength,
    durationMs,
    sampleRate: CAMERA_SAMPLE_RATE,
    channels: CAMERA_CHANNELS,
    bitDepth: CAMERA_BIT_DEPTH,
  };
}

function isDisallowedScalar(code: number): boolean {
  return (
    code < 0x20 ||
    code === 0x7f ||
    (code >= 0x0080 && code <= 0x009f) ||
    (code >= 0x200b && code <= 0x200f) ||
    (code >= 0x202a && code <= 0x202e) ||
    (code >= 0x2066 && code <= 0x2069) ||
    (code >= 0xd800 && code <= 0xdfff) ||
    code === 0xfeff ||
    (code >= 0xfffe && code <= 0xffff)
  );
}

function isValidSlotScalar(code: number): boolean {
  if (code < 0x80) {
    return (
      (code >= 48 && code <= 57) ||
      (code >= 65 && code <= 90) ||
      (code >= 97 && code <= 122) ||
      code === 46 ||
      code === 95 ||
      code === 45 ||
      code === 32
    );
  }
  return !isDisallowedScalar(code);
}

export function normalizeSlotTitle(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > 60) fail(400, 'invalid_title');
  if (trimmed.startsWith('.') || trimmed.includes('..')) fail(400, 'invalid_title');
  for (const ch of trimmed) {
    const code = ch.codePointAt(0)!;
    if (!isValidSlotScalar(code)) fail(400, 'invalid_title');
  }
  if (new TextEncoder().encode(trimmed).byteLength > MAX_SLOT_NAME_UTF8_BYTES) {
    fail(400, 'invalid_title');
  }
  return trimmed;
}

export function normalizePlainText(raw: string, maxLength: number): string {
  const trimmed = raw.trim();
  if (trimmed.length > maxLength) fail(400, 'invalid_schema');
  for (const ch of trimmed) {
    const code = ch.codePointAt(0)!;
    if (isDisallowedScalar(code)) fail(400, 'invalid_schema');
  }
  return trimmed;
}

export function normalizeTags(raw: unknown): string[] {
  if (!Array.isArray(raw) || raw.length > 5) fail(400, 'invalid_schema');
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of raw) {
    if (typeof item !== 'string') fail(400, 'invalid_schema');
    const clean = normalizePlainText(item, 20);
    if (!clean) fail(400, 'invalid_schema');
    const key = clean.toLowerCase();
    if (seen.has(key)) fail(400, 'invalid_schema');
    seen.add(key);
    out.push(clean);
  }
  return out;
}
