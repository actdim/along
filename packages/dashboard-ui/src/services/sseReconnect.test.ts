import { describe, expect, it } from 'vitest';
import { isNewEvent, nextBackoffMs, parseEventId, SSE_BACKOFF_MAX_MS } from './sseReconnect';

describe('nextBackoffMs', () => {
  it('doubles per attempt and caps at the maximum', () => {
    expect(nextBackoffMs(0)).toBe(1000);
    expect(nextBackoffMs(1)).toBe(2000);
    expect(nextBackoffMs(3)).toBe(8000);
    expect(nextBackoffMs(20)).toBe(SSE_BACKOFF_MAX_MS);
  });

  it('treats negative attempts as zero', () => {
    expect(nextBackoffMs(-5)).toBe(1000);
  });
});

describe('parseEventId', () => {
  it('parses non-negative integers only', () => {
    expect(parseEventId('0')).toBe(0);
    expect(parseEventId('12')).toBe(12);
    expect(parseEventId('')).toBeNull();
    expect(parseEventId(null)).toBeNull();
    expect(parseEventId('abc')).toBeNull();
    expect(parseEventId('-1')).toBeNull();
    expect(parseEventId('1.5')).toBeNull();
  });
});

describe('isNewEvent', () => {
  it('drops replayed events at or below the last seen id', () => {
    expect(isNewEvent(3, 3)).toBe(false);
    expect(isNewEvent(2, 3)).toBe(false);
    expect(isNewEvent(4, 3)).toBe(true);
  });

  it('accepts everything before any id is seen or when id is missing', () => {
    expect(isNewEvent(0, null)).toBe(true);
    expect(isNewEvent(null, 5)).toBe(true);
  });
});
