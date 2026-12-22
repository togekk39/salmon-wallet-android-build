import type { AnalyticsBatch, AnalyticsTransport } from './types';

/** Endpoint path on salmon-api. Follows the existing `/v1/...` convention. */
export const EVENTS_ENDPOINT = 'disabled';

/** The backend refused the batch itself (a 4xx other than 408 or 429): resending it cannot help. */
export class AnalyticsIngestRefusedError extends Error {
  constructor(readonly status: number) {
    super(`analytics ingest refused the batch with ${status}`);
    this.name = 'AnalyticsIngestRefusedError';
  }
}

/** Whether a failed send is worth repeating: a network error, a timeout, a 5xx, 408 or 429. */
export function isRetryable(error: unknown): boolean {
  return !(error instanceof AnalyticsIngestRefusedError);
}

export function createHttpTransport(_storeBuild = false): AnalyticsTransport {
  throw new Error('Telemetry disabled');
}

/** A transport that records batches in memory. Useful for tests and previews. */
export function createMemoryTransport(): AnalyticsTransport & {
  readonly batches: AnalyticsBatch[];
} {
  const batches: AnalyticsBatch[] = [];
  return {
    batches,
    async send(batch: AnalyticsBatch): Promise<void> {
      batches.push(batch);
    },
  };
}
