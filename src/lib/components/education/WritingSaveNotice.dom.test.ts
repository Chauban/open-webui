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
			problem: {
				message: '稿件状态已变化',
				retryable: false,
				login: false,
				conflict: true,
				baselineSubmitted: false
			},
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
			problem: {
				message: '服务器暂时无法保存',
				retryable: true,
				login: false,
				conflict: false,
				baselineSubmitted: false
			}
		},
		context
	});
	expect(screen.queryByRole('button', { name: '重新加载最新稿件' })).toBeNull();
	expect(screen.getByRole('button', { name: '重试保存' })).toBeTruthy();
});

test('初稿已确认时给出明确指引和撤回初稿出口，重试与重新加载都不是出路', async () => {
	const withdraw = vi.fn();
	render(WritingSaveNotice, {
		props: {
			problem: {
				message: '这份初稿已经确认过',
				retryable: false,
				login: false,
				conflict: true,
				baselineSubmitted: true
			},
			canWithdrawDraft: true,
			onWithdrawDraft: withdraw
		},
		context
	});
	expect(screen.getByText(/重试保存和重新加载都解除不了/)).toBeTruthy();
	// 初稿已确认时不再显示「另一处改过稿件」的冲突指引，避免学生按错误的路径处理。
	expect(screen.queryByText(/另一处已经改过这份稿件/)).toBeNull();
	await fireEvent.click(screen.getByRole('button', { name: '撤回初稿重新开始' }));
	expect(withdraw).toHaveBeenCalledTimes(1);
});

test('此刻不允许撤回初稿时只给指引，不给撤回入口', () => {
	render(WritingSaveNotice, {
		props: {
			problem: {
				message: '这份初稿已经确认过',
				retryable: false,
				login: false,
				conflict: true,
				baselineSubmitted: true
			},
			canWithdrawDraft: false
		},
		context
	});
	expect(screen.getByText(/重试保存和重新加载都解除不了/)).toBeTruthy();
	expect(screen.queryByRole('button', { name: '撤回初稿重新开始' })).toBeNull();
});
