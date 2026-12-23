// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';
import WritingSaveNotice from './WritingSaveNotice.svelte';

afterEach(cleanup);

const context = new Map([['i18n', readable({ t: (key: string) => key })]]);

test('存稿失败时给出重试保存，冲突时额外给出重新加载最新稿件', async () => {
	const retry = vi.fn();
	const reload = vi.fn();
	render(WritingSaveNotice, {
		props: {
			problem: { message: '稿件状态已变化', retryable: false, login: false, conflict: true },
			onRetry: retry,
			onReload: reload
		},
		context
	});
	expect(screen.getByTestId('writing-save-notice')).toBeTruthy();
	expect(screen.getByText(/另一处已经改过这份稿件/)).toBeTruthy();
	await fireEvent.click(screen.getByRole('button', { name: '重试保存' }));
	expect(retry).toHaveBeenCalledTimes(1);
	await fireEvent.click(screen.getByRole('button', { name: '重新加载最新稿件' }));
	expect(reload).toHaveBeenCalledTimes(1);
});

test('非冲突失败不显示重新加载最新稿件', () => {
	render(WritingSaveNotice, {
		props: {
			problem: { message: '服务器暂时无法保存', retryable: true, login: false, conflict: false }
		},
		context
	});
	expect(screen.queryByRole('button', { name: '重新加载最新稿件' })).toBeNull();
	expect(screen.getByRole('button', { name: '重试保存' })).toBeTruthy();
});
