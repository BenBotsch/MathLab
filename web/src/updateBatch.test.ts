import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createBatcher, UPDATE_INTERVAL_MS } from "./updateBatch";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

function collect() {
  const deliveries: (readonly number[])[] = [];
  return {
    deliveries,
    onFlush: (items: readonly number[]) => void deliveries.push(items),
  };
}

describe("createBatcher", () => {
  it("delivers the first item after a quiet period at once", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    batcher.push(1);
    expect(deliveries).toEqual([[1]]);
  });

  it("holds items that arrive within the interval and delivers them together, in order", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    batcher.push(1);
    batcher.push(2);
    batcher.push(3);
    expect(deliveries).toEqual([[1]]);
    vi.advanceTimersByTime(UPDATE_INTERVAL_MS);
    expect(deliveries).toEqual([[1], [2, 3]]);
  });

  it("goes idle after a quiet interval and delivers the next item at once again", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    batcher.push(1);
    vi.advanceTimersByTime(UPDATE_INTERVAL_MS * 3);
    batcher.push(2);
    expect(deliveries).toEqual([[1], [2]]);
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(UPDATE_INTERVAL_MS);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("delivers at most a few times per second at 1000 items per second and loses none", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    for (let item = 0; item < 1000; item += 1) {
      batcher.push(item);
      vi.advanceTimersByTime(1);
    }
    vi.advanceTimersByTime(UPDATE_INTERVAL_MS);
    expect(deliveries.length).toBeLessThanOrEqual(
      1 + Math.ceil(1000 / UPDATE_INTERVAL_MS),
    );
    expect(deliveries.flat()).toEqual(
      Array.from({ length: 1000 }, (_, item) => item),
    );
  });

  it("keeps the delivery count flat when 1000 items arrive in one burst", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    for (let item = 0; item < 1000; item += 1) batcher.push(item);
    vi.advanceTimersByTime(UPDATE_INTERVAL_MS);
    expect(deliveries).toHaveLength(2);
    expect(deliveries.flat()).toHaveLength(1000);
  });

  it("discards waiting items and stops its timer on cancel", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    batcher.push(1);
    batcher.push(2);
    batcher.cancel();
    expect(vi.getTimerCount()).toBe(0);
    vi.advanceTimersByTime(UPDATE_INTERVAL_MS * 4);
    expect(deliveries).toEqual([[1]]);
  });

  it("starts fresh after cancel", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush);
    batcher.push(1);
    batcher.cancel();
    batcher.push(2);
    expect(deliveries).toEqual([[1], [2]]);
  });

  it("honours a custom interval", () => {
    const { deliveries, onFlush } = collect();
    const batcher = createBatcher<number>(onFlush, 40);
    batcher.push(1);
    batcher.push(2);
    vi.advanceTimersByTime(39);
    expect(deliveries).toEqual([[1]]);
    vi.advanceTimersByTime(1);
    expect(deliveries).toEqual([[1], [2]]);
  });
});
