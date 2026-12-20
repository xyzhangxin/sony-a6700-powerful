export interface Env {
  DB: D1Database;
  REPORTS: R2Bucket;
  SHUTTER_SOUNDS: R2Bucket;
  INGRESS_LIMITER?: { limit(input: {key: string}): Promise<{success: boolean}> };
  ENVIRONMENT: string;
  FEEDBACK_ENABLED?: string;
  TELEMETRY_ENABLED?: string;
  SHUTTER_SOUNDS_ENABLED?: string;
  FEEDBACK_DAILY_COUNT?: string;
  FEEDBACK_DAILY_BYTES?: string;
  INSTALL_DAILY_NEW?: string;
  SHUTTER_SOUND_DAILY_UPLOADS?: string;
  ALLOWED_ORIGINS?: string;
  INSTANCE_HMAC_KEY?: string;
  ADMIN_READ_TOKEN?: string;
  ADMIN_WRITE_TOKEN?: string;
  ADMIN_HOSTNAME?: string;
  UPDATE_PUBLIC_KEY?: string;
  UPDATE_KEY_ID?: string;
  UPDATE_STABLE?: string;
  UPDATE_TESTING?: string;
}
export type Obj = Record<string, unknown>;
export const VERSION = '0.2.0';
export const DAY = 86400;
