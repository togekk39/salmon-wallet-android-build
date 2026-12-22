/**
 * API Configuration
 * Migrated from salmon-wallet-v2/src/adapter/constants/environment.js
 *
 * Environments:
 * - local: For local development, supports Docker via env vars
 * - staging: Staging environment (TODO: update when ready)
 * - production: Production environment (TODO: update when ready)
 */

// Environment types supported by the application
// Note: 'development' environment has been deprecated and removed
export type Environment = 'local' | 'staging' | 'production';

// Valid environment values for type guards
const VALID_ENVIRONMENTS: Environment[] = ['local', 'staging', 'production'];

// The legacy REST client is not a transport in the direct build. No environment
// value can re-enable an official host or install a remote network catalog.
const API_URLS: Record<Environment, string> = { local: '', staging: '', production: '' };
const STATIC_API_URLS = API_URLS;
export function getLocalApiUrl(_host?: string, _port?: number): string {
  throw new Error('Legacy API disabled');
}
export function declaredEnvironment(): Environment | undefined {
  const declared = process.env.EXPO_PUBLIC_SALMON_ENV;
  return declared && isValidEnvironment(declared) ? declared : undefined;
}

/**
 * Detect the current environment from environment variables
 */
export function detectEnvironment(): Environment {
  const declared = declaredEnvironment();
  if (declared) {
    return declared;
  }

  // Check NODE_ENV as fallback
  const nodeEnv = typeof process !== 'undefined' ? process.env?.NODE_ENV : undefined;

  switch (nodeEnv) {
    case 'production':
      return 'production';
    case 'test':
    case 'development': // Map deprecated NODE_ENV=development to 'local'
      return 'local';
    default:
      // Unset or non-standard: a build that says nothing is treated as the
      // one that ships.
      return 'production';
  }
}

/**
 * Type guard to check if a string is a valid Environment
 */
function isValidEnvironment(value: string): value is Environment {
  return VALID_ENVIRONMENTS.includes(value as Environment);
}

export function getApiUrl(env?: Environment) {
  return API_URLS[env ?? detectEnvironment()];
}
export function getStaticApiUrl(env?: Environment) {
  return STATIC_API_URLS[env ?? detectEnvironment()];
}
export function getAnalyticsUrl(_storeBuild: boolean): never {
  throw new Error('Telemetry disabled');
}

export const apiConfig = {
  get baseUrl(): string {
    return getApiUrl();
  },
  get staticBaseUrl(): string {
    return getStaticApiUrl();
  },
  get environment(): Environment {
    return detectEnvironment();
  },
};

// Export constants for direct access
export const API_URL_MAP = API_URLS;
export const STATIC_API_URL_MAP = STATIC_API_URLS;
