// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';
import ReadingLock from './ReadingLock.svelte';

afterEach(cleanup);
test('locks keyboard interaction with the draft and releases it when reading ends', async () => {
	const { container, rerender } = render(ReadingLock, {
		props: { locked: false },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	expect((container.firstElementChild?.firstElementChild as HTMLElement).inert).toBe(false);
	await rerender({ locked: true });
	expect((container.firstElementChild?.firstElementChild as HTMLElement).inert).toBe(true);
	expect(container.querySelector('[aria-busy="true"]')).toBeTruthy();
	expect(screen.getByRole('status').textContent).toContain('暂时无法编辑或提交');
	await rerender({ locked: false });
	expect((container.firstElementChild?.firstElementChild as HTMLElement).inert).toBe(false);
	expect(screen.queryByRole('status')).toBeNull();
});

test('卡住时在锁定容器之外给出可点的恢复控件', async () => {
	const reread = vi.fn();
	const refresh = vi.fn();
	const { container, rerender } = render(ReadingLock, {
		props: { locked: true, stuck: true, onReread: reread, onRefresh: refresh },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	const lockedWrapper = container.firstElementChild?.firstElementChild as HTMLElement;
	expect(lockedWrapper.inert).toBe(true);
	const recovery = screen.getByTestId('reading-lock-recovery');
	expect(lockedWrapper.contains(recovery)).toBe(false);
	expect(recovery.closest('[inert]')).toBeNull();
	expect(recovery.textContent).toContain('重新打开作业即可继续');
	await fireEvent.click(screen.getByRole('button', { name: '重新读取' }));
	await fireEvent.click(screen.getByRole('button', { name: '刷新状态' }));
	expect(reread).toHaveBeenCalledTimes(1);
	expect(refresh).toHaveBeenCalledTimes(1);
	await rerender({ locked: true, stuck: false });
	expect(screen.queryByTestId('reading-lock-recovery')).toBeNull();
});

test('keeps the draft locked without repeating progress already shown in chat', async () => {
	const { container, rerender } = render(ReadingLock, {
		props: { locked: true, showProgress: false },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	expect((container.firstElementChild?.firstElementChild as HTMLElement).inert).toBe(true);
	expect(container.querySelector('[aria-busy="true"]')).toBeTruthy();
	expect(container.querySelector('.absolute.inset-0')).toBeTruthy();
	expect(screen.queryByRole('status')).toBeNull();
	await rerender({ locked: true, showProgress: true });
	expect(screen.getAllByRole('status')).toHaveLength(1);
	await rerender({ locked: false, showProgress: false });
	expect((container.firstElementChild?.firstElementChild as HTMLElement).inert).toBe(false);
	expect(container.querySelector('.absolute.inset-0')).toBeNull();
});

test('取消等待入口在 inert 容器之外，锁定时也点得到', async () => {
	const cancel = vi.fn();
	const { container, rerender } = render(ReadingLock, {
		props: { locked: true, startedAt: Date.now(), onCancel: cancel },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	const lockedWrapper = container.firstElementChild?.firstElementChild as HTMLElement;
	expect(lockedWrapper.inert).toBe(true);
	const button = screen.getByTestId('reading-cancel');
	expect(lockedWrapper.contains(button)).toBe(false);
	expect(button.closest('[inert]')).toBeNull();
	await fireEvent.click(button);
	expect(cancel).toHaveBeenCalledTimes(1);
	// 进度已经在对话里显示时，遮罩上仍然要给出取消入口。
	await rerender({ locked: true, showProgress: false, startedAt: Date.now(), onCancel: cancel });
	expect(screen.queryByRole('status')).toBeNull();
	const overlayCancel = screen.getByTestId('reading-cancel');
	expect(overlayCancel.closest('[inert]')).toBeNull();
	await fireEvent.click(overlayCancel);
	expect(cancel).toHaveBeenCalledTimes(2);
});

test('锁定期间显示已等待时间，解锁后不再计时', async () => {
	vi.useFakeTimers();
	const { container, rerender } = render(ReadingLock, {
		props: { locked: true, startedAt: Date.now() },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('0');
	await vi.advanceTimersByTimeAsync(2000);
	expect(screen.getByTestId('wait-elapsed').dataset.waitSeconds).toBe('2');
	await rerender({ locked: false, startedAt: Date.now() });
	expect(screen.queryByTestId('wait-elapsed')).toBeNull();
	// 解锁即卸载进度组件，定时器必须跟着清掉。
	expect(vi.getTimerCount()).toBe(0);
	vi.useRealTimers();
	expect(container.firstElementChild).toBeTruthy();
});
