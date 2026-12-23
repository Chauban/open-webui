// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';
import ReadingProgress from './ReadingProgress.svelte';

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
	const { unmount } = render(ReadingProgress, { props: { startedAt }, context });
	expect(screen.getByRole('status').textContent).toContain('暂时无法编辑或提交');
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('0');
	await vi.advanceTimersByTimeAsync(5000);
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('5');
	unmount();
	expect(vi.getTimerCount()).toBe(0);
});

test('传入取消回调时给出可点的取消等待出口，不传就没有', async () => {
	const cancel = vi.fn();
	const { unmount } = render(ReadingProgress, { props: { onCancel: cancel }, context });
	await fireEvent.click(screen.getByTestId('reading-cancel'));
	expect(cancel).toHaveBeenCalledTimes(1);
	unmount();
	render(ReadingProgress, { props: {}, context });
	expect(screen.queryByTestId('reading-cancel')).toBeNull();
});

test('自动重试时切换阶段文案，计时照常进行', async () => {
	vi.useFakeTimers();
	const { rerender } = render(ReadingProgress, { props: { startedAt: Date.now() }, context });
	expect(screen.getByRole('status').textContent).toContain('AI 正在阅读');
	await rerender({ retrying: true, startedAt: Date.now() });
	expect(screen.getByRole('status').textContent).toContain('响应较慢，正在自动重试');
	expect(screen.getByTestId('wait-elapsed')).toBeTruthy();
});
