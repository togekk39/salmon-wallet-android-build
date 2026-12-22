/**
 * API Client
 * Migrated from salmon-wallet-v2/src/adapter/services/axios-wrapper.js
 * and salmon-wallet-v2/src/adapter/services/network-service.js
 */

import axios, {
  AxiosError,
  AxiosInstance,
  AxiosRequestConfig,
  AxiosResponse,
  InternalAxiosRequestConfig,
} from 'axios';
import { getStaticApiUrl, Environment } from './config';

// ============================================================================
// Request/Response Types
// ============================================================================

/**
 * Generic API response wrapper
 */
export interface ApiResponse<T = unknown> {
  data: T;
  status: number;
  statusText: string;
  headers: Record<string, string>;
}

/**
 * API error response structure
 * Supports both v3 format ({ message, code, details }) and
 * backend OAuth 2.0 format ({ error, error_description })
 */
export interface ApiErrorResponse {
  message?: string;
  code?: string;
  details?: Record<string, unknown>;
  error?: string;
  error_description?: string;
}

/**
 * Custom API error class with typed response
 */
export class ApiError extends Error {
  public readonly status: number;
  public readonly code?: string;
  public readonly details?: Record<string, unknown>;
  public readonly originalError?: AxiosError;

  constructor(
    message: string,
    status: number,
    code?: string,
    details?: Record<string, unknown>,
    originalError?: AxiosError
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.originalError = originalError;
  }

  /**
   * Check if the error is a network error (no response received)
   */
  isNetworkError(): boolean {
    return this.status === 0;
  }

  /**
   * Check if the error is a client error (4xx)
   */
  isClientError(): boolean {
    return this.status >= 400 && this.status < 500;
  }

  /**
   * Check if the error is a server error (5xx)
   */
  isServerError(): boolean {
    return this.status >= 500;
  }

  /**
   * Check if the error is an authentication error (401)
   */
  isAuthError(): boolean {
    return this.status === 401;
  }

  /**
   * Check if the error is a forbidden error (403)
   */
  isForbidden(): boolean {
    return this.status === 403;
  }

  /**
   * Check if the error is a not found error (404)
   */
  isNotFound(): boolean {
    return this.status === 404;
  }
}

// ============================================================================
// Client Configuration Types
// ============================================================================

/**
 * Configuration options for creating an API client
 */
export interface ApiClientConfig {
  /** Base URL for the API (overrides environment-based URL) */
  baseUrl?: string;
  /** Environment to use for URL resolution */
  environment?: Environment;
  /** Request timeout in milliseconds (default: 10000) */
  timeout?: number;
  /** Retries for idempotent requests that failed without a response or with a 5xx (default: 2) */
  retries?: number;
  /** Custom headers to include in all requests */
  headers?: Record<string, string>;
  /** Enable request/response logging (default: false) */
  debug?: boolean;
  /** Custom error handler */
  onError?: (error: ApiError) => void;
  /** Custom request interceptor */
  onRequest?: (config: InternalAxiosRequestConfig) => InternalAxiosRequestConfig;
  /** Custom response interceptor */
  onResponse?: <T>(response: AxiosResponse<T>) => AxiosResponse<T>;
  /** Skip default Content-Type and Accept headers (useful for CDN/static API requests) */
  skipContentTypeHeaders?: boolean;
}

// ============================================================================
// Platform header
// ============================================================================

/** The platform the app runs on, as the backend's availability gate reads it (spec 018). */
export type ApiPlatform = 'ios' | 'android' | 'extension';

export const PLATFORM_HEADER = 'X-Salmon-Platform';

let apiPlatform: ApiPlatform | null = null;

/**
 * Names the platform on every request from now on. Each app calls this once
 * at boot; a client that never does sends no header, and the backend then
 * evaluates it as the most restrictive platform.
 */
export function setApiPlatform(platform: ApiPlatform): void {
  apiPlatform = platform;
}

export function getApiPlatform(): ApiPlatform | null {
  return apiPlatform;
}

function withPlatformHeader(config: InternalAxiosRequestConfig): InternalAxiosRequestConfig {
  if (!apiPlatform) return config;
  const headers = config.headers as unknown as
    { set?: (name: string, value: string) => void } | Record<string, string> | undefined;
  if (headers && typeof (headers as { set?: unknown }).set === 'function') {
    (headers as { set: (name: string, value: string) => void }).set(PLATFORM_HEADER, apiPlatform);
  } else {
    config.headers = {
      ...(headers as Record<string, string>),
      [PLATFORM_HEADER]: apiPlatform,
    } as never;
  }
  return config;
}

// ============================================================================
// Client Factory
// ============================================================================

/**
 * Longest `Retry-After` we will sleep through before handing the error to the
 * caller. Beyond this the user is better served by an error they can act on
 * than by a spinner that hides a minute-long wait.
 */
const MAX_RETRY_AFTER_MS = 5_000;

/**
 * Reads a `Retry-After` header expressed in seconds (what the backend's rate
 * limiter sends) and returns it in milliseconds, or null when it is absent,
 * unparseable, or longer than we are willing to wait.
 */
export function parseRetryAfter(headers: unknown): number | null {
  const raw =
    headers && typeof headers === 'object'
      ? ((headers as Record<string, unknown>)['retry-after'] ??
        (headers as Record<string, unknown>)['Retry-After'])
      : undefined;

  const seconds = Number(raw);
  if (!Number.isFinite(seconds) || seconds <= 0) return null;

  const ms = seconds * 1000;
  return ms <= MAX_RETRY_AFTER_MS ? ms : null;
}

/**
 * How long to wait before retrying a failed request, or null to give up.
 *
 * Only idempotent (GET) requests are retried, and only for failures a retry
 * can plausibly fix: no response at all (status 0 — DNS, TLS, dropped
 * connection, timeout), a 5xx, or a 429 from the backend's per-IP rate
 * limiter.
 *
 * A 429 waits exactly as long as the server asked. Retrying earlier only
 * consumes another slot in the same window, and a rate limiter that answers
 * with `Retry-After` is telling us something more precise than our own
 * backoff curve knows. Without a usable hint we do not retry at all, for the
 * same reason.
 *
 * @returns delay in milliseconds, or null when the request must not be retried
 */
export function resolveRetryDelay({
  method,
  status,
  attempt,
  retries,
  headers,
}: {
  method?: string;
  status: number;
  attempt: number;
  retries: number;
  headers?: unknown;
}): number | null {
  if (method?.toLowerCase() !== 'get') return null;
  if (attempt >= retries) return null;

  if (status === 429) return parseRetryAfter(headers);
  if (status !== 0 && status < 500) return null;

  // Jittered exponential backoff, so a backend hiccup does not turn every
  // client into a synchronized retry storm.
  return 500 * 2 ** attempt + Math.random() * 250;
}

/**
 * Create a configured axios instance with interceptors
 */
export function createApiClient(config: ApiClientConfig = {}): AxiosInstance {
  // Deny even absolute URLs and per-request adapters before dispatch.
  const client = axios.create({ timeout: config.timeout ?? 10000 });
  client.interceptors.request.use(() => {
    throw new ApiError('Service unavailable in direct RPC mode', 403, 'OFFICIAL_SERVICE_DISABLED');
  });
  return client;
}

/**
 * Transform axios error to ApiError
 */
function transformError(error: AxiosError<ApiErrorResponse>): ApiError {
  if (error.response) {
    // Server responded with an error status
    const { status, data } = error.response;
    const message =
      data?.message || data?.error_description || error.message || 'An error occurred';
    const code = data?.code || data?.error;
    const details = data?.details;

    return new ApiError(message, status, code, details, error);
  } else if (error.request) {
    // Request was made but no response received (network error)
    return new ApiError(
      'Network error: Unable to reach the server',
      0,
      'NETWORK_ERROR',
      undefined,
      error
    );
  } else {
    // Error setting up the request
    return new ApiError(
      error.message || 'Request configuration error',
      0,
      'REQUEST_ERROR',
      undefined,
      error
    );
  }
}

// ============================================================================
// Pre-configured Client Instances
// ============================================================================

/**
 * Default API client using environment-based configuration
 */
export const apiClient = createApiClient();

/**
 * Static API client for static content endpoints (CDN)
 * Does not send Content-Type/Accept headers which can cause 404 on CloudFront
 */
export const staticApiClient = createApiClient({
  baseUrl: getStaticApiUrl(),
  skipContentTypeHeaders: true,
});

// ============================================================================
// Typed Request Helpers
// ============================================================================

/**
 * Make a typed GET request
 */
export async function get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const response = await apiClient.get<T>(url, config);
  return response.data;
}

/**
 * Make a typed POST request
 */
export async function post<T, D = unknown>(
  url: string,
  data?: D,
  config?: AxiosRequestConfig
): Promise<T> {
  const response = await apiClient.post<T>(url, data, config);
  return response.data;
}

/**
 * Make a typed PUT request
 */
export async function put<T, D = unknown>(
  url: string,
  data?: D,
  config?: AxiosRequestConfig
): Promise<T> {
  const response = await apiClient.put<T>(url, data, config);
  return response.data;
}

/**
 * Make a typed PATCH request
 */
export async function patch<T, D = unknown>(
  url: string,
  data?: D,
  config?: AxiosRequestConfig
): Promise<T> {
  const response = await apiClient.patch<T>(url, data, config);
  return response.data;
}

/**
 * Make a typed DELETE request
 */
export async function del<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const response = await apiClient.delete<T>(url, config);
  return response.data;
}

// ============================================================================
// Export axios for advanced usage
// ============================================================================

export { axios };
export type { AxiosInstance, AxiosRequestConfig, AxiosResponse, AxiosError };
