// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/svelte';
import { fireEvent } from '@testing-library/dom';
import { readable } from 'svelte/store';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import DiscussionLedger from './DiscussionLedger.svelte';
import type { DiscussionLedgerItem } from '$lib/apis/education';

const api = vi.hoisted(() => ({
	createDiscussionLedgerItem: vi.fn(),
	updateDiscussionLedgerItem: vi.fn(),
	deleteDiscussionLedgerItem: vi.fn()
}));
vi.mock('$lib/apis/education', async (original) => ({
	...(await original<typeof import('$lib/apis/education')>()),
	...api
}));

const t = (key: string, options?: Record<string, unknown>) =>
	key.replace(/\{\{(\w+)\}\}/g, (_match, name) => String(options?.[name] ?? ''));
const context = new Map([['i18n', readable({ t })]]);

const item = (overrides: Partial<DiscussionLedgerItem> = {}): DiscussionLedgerItem => ({
	id: 'i1',
	summary: '理由和证据之间需要解释',
	note: '',
	status: 'open',
	source: 'manual',
	created_at: 1,
	updated_at: 1,
	...overrides
});

const button = (container: HTMLElement, label: string) =>
	[...container.querySelectorAll('button')].find((entry) => entry.textContent === label)!;

beforeEach(() => {
	localStorage.token = 'token';
});

afterEach(() => {
	cleanup();
	vi.clearAllMocks();
});

test('展示处理进度并切换条目状态', async () => {
	api.updateDiscussionLedgerItem.mockResolvedValue({
		discussion_ledger: [item({ status: 'resolved' })]
	});
	const onChange = vi.fn();
	const rendered = render(DiscussionLedger, {
		props: { sessionId: 's1', items: [item()], onChange },
		context
	});
	expect(rendered.getByTestId('discussion-ledger-progress').textContent).toContain('已处理 0/1');
	await fireEvent.click(button(rendered.container, '已修改'));
	expect(api.updateDiscussionLedgerItem).toHaveBeenCalledWith('token', 's1', 'i1', {
		status: 'resolved'
	});
	await vi.waitFor(() => expect(onChange).toHaveBeenCalledWith([item({ status: 'resolved' })]));
});

test('可以手动新增一条要点', async () => {
	api.createDiscussionLedgerItem.mockResolvedValue({
		discussion_ledger: [item(), item({ id: 'i2', summary: '补上证据来源' })]
	});
	const onChange = vi.fn();
	const rendered = render(DiscussionLedger, {
		props: { sessionId: 's1', items: [item()], onChange },
		context
	});
	const input = rendered.container.querySelector('input')!;
	await fireEvent.input(input, { target: { value: '补上证据来源' } });
	await fireEvent.click(button(rendered.container, '加入台账'));
	expect(api.createDiscussionLedgerItem).toHaveBeenCalledWith('token', 's1', {
		summary: '补上证据来源',
		source: 'manual'
	});
	await vi.waitFor(() =>
		expect(onChange).toHaveBeenCalledWith([item(), item({ id: 'i2', summary: '补上证据来源' })])
	);
});

test('已批改的作业只读：不能新增也不能删除', () => {
	const rendered = render(DiscussionLedger, {
		props: { sessionId: 's1', items: [item()], readonly: true },
		context
	});
	expect(rendered.container.querySelector('input')).toBeNull();
	expect(button(rendered.container, '已修改').disabled).toBe(true);
	expect(
		[...rendered.container.querySelectorAll('button')].some((entry) => entry.textContent === '删除')
	).toBe(false);
});
