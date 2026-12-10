/** Pure helpers for SSE reconnect logic (backoff and Last-Event-ID dedupe). */

export const SSE_BACKOFF_BASE_MS = 1000;
export const SSE_BACKOFF_MAX_MS = 30000;

/** Exponential backoff delay for the given 0-based reconnect attempt, capped. */
export function nextBackoffMs(
  attempt: number,
  baseMs: number = SSE_BACKOFF_BASE_MS,
  maxMs: number = SSE_BACKOFF_MAX_MS,
): number {
  const safeAttempt = Math.max(0, Math.floor(attempt));
  return Math.min(maxMs, baseMs * 2 ** safeAttempt);
}

/** Parse an SSE `lastEventId` string; returns null when absent or not a non-negative integer. */
export function parseEventId(raw: string | null | undefined): number | null {
  if (raw === null || raw === undefined || raw.trim() === '') {
    return null;
  }
  const n = Number(raw);
  return Number.isInteger(n) && n >= 0 ? n : null;
}

/**
 * Decide whether an event with `eventId` is new given the highest id already seen.
 * Events without an id are always accepted. A replay after a manual reconnect
 * (server restarts at id 0) is therefore deduplicated without duplicates.
 */
export function isNewEvent(eventId: number | null, lastSeenId: number | null): boolean {
  if (eventId === null || lastSeenId === null) {
    return true;
  }
  return eventId > lastSeenId;
}
