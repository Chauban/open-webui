import { afterEach, expect, test, vi } from 'vitest';
import { READING_STALL_MS, createReadingWatchdog } from './reading-watchdog';

afterEach(() => {
	vi.useRealTimers();
});

test('默认阈值是 180 秒，覆盖一次合法初读的最长耗时', () => {
	expect(READING_STALL_MS).toBe(180_000);
});

test('超过阈值没有进展才判定卡住，有进展就重新计时', () => {
	vi.useFakeTimers();
	const stalled = vi.fn();
	const watchdog = createReadingWatchdog(stalled, 1000);

	watchdog.progress();
	vi.advanceTimersByTime(999);
	expect(stalled).not.toHaveBeenCalled();

	watchdog.progress();
	vi.advanceTimersByTime(999);
	expect(stalled).not.toHaveBeenCalled();

	vi.advanceTimersByTime(1);
	expect(stalled).toHaveBeenCalledTimes(1);
});

test('触发卡住后必须显式重新计时，否则恢复控件会永久失效', () => {
	vi.useFakeTimers();
	const stalled = vi.fn();
	const watchdog = createReadingWatchdog(stalled, 1000);

	watchdog.progress();
	expect(watchdog.isArmed()).toBe(true);
	vi.advanceTimersByTime(1000);
	expect(stalled).toHaveBeenCalledTimes(1);
	expect(watchdog.isArmed()).toBe(false);

	// 恢复动作（刷新状态 / 重新读取）显式重新武装看门狗。
	watchdog.progress();
	expect(watchdog.isArmed()).toBe(true);
	vi.advanceTimersByTime(999);
	expect(stalled).toHaveBeenCalledTimes(1);
	vi.advanceTimersByTime(1);
	expect(stalled).toHaveBeenCalledTimes(2);
});

test('锁定解除后不再触发', () => {
	vi.useFakeTimers();
	const stalled = vi.fn();
	const watchdog = createReadingWatchdog(stalled, 1000);

	watchdog.progress();
	watchdog.stop();
	vi.advanceTimersByTime(5000);
	expect(stalled).not.toHaveBeenCalled();
});
