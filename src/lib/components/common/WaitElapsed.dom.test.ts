// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';
import WaitElapsed from './WaitElapsed.svelte';

afterEach(() => {
	cleanup();
	vi.useRealTimers();
});

const context = new Map([
	[
		'i18n',
		readable({
			t: (key: string, options?: Record<string, unknown>) =>
				key.replace(/{{(\w+)}}/g, (_match, name) => String(options?.[name] ?? ''))
		})
	]
]);

test('实时显示已等待时间，卸载时清掉定时器', async () => {
	vi.useFakeTimers();
	const startedAt = Date.now();
	const { unmount } = render(WaitElapsed, { props: { startedAt }, context });
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('0');
	await vi.advanceTimersByTimeAsync(3000);
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('3');
	expect(screen.getByTestId('wait-elapsed').textContent).toContain('3');
	await vi.advanceTimersByTimeAsync(60_000);
	expect(screen.getByTestId('wait-elapsed').textContent).toContain('1');
	unmount();
	expect(vi.getTimerCount()).toBe(0);
});

test('startedAt 变化时从新的起点重新计时', async () => {
	vi.useFakeTimers();
	const { rerender } = render(WaitElapsed, { props: { startedAt: Date.now() }, context });
	await vi.advanceTimersByTimeAsync(5000);
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('5');
	// 锁定不中断地切到下一次等待：计时必须换起点，不能从旧起点一路累计。
	await rerender({ startedAt: Date.now() });
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('0');
	await vi.advanceTimersByTimeAsync(2000);
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('2');
});
