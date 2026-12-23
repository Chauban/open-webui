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
