// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { teachingApi } from '$lib/apis/education/teaching';
import TeachingModels from './TeachingModels.svelte';

vi.mock('$lib/apis/education/teaching', () => ({ teachingApi: vi.fn() }));
const publicModel = { id: 'public-model', name: '公开模型' };
const context = new Map([['i18n', readable({ t: (key: string) => key })]]);

beforeEach(() => {
	vi.clearAllMocks();
	vi.mocked(teachingApi).mockResolvedValue({
		snapshot: 'snapshot',
		options: [publicModel],
		assignments: [],
		policy: { model_ids: ['public-model', 'private-model'], recommended_model_id: 'private-model' }
	});
});
afterEach(cleanup);

test('已授权但当前不可选的模型始终列出，即使没有关联作业', async () => {
	render(TeachingModels, { context });
	await screen.findByText('private-model');
	expect(screen.getAllByRole('checkbox')).toHaveLength(1);
	expect(screen.getByRole('checkbox', { name: '公开模型' })).toBeTruthy();
});

test('推荐列表及保存内容排除非公开的已选项', async () => {
	render(TeachingModels, { context });
	await vi.waitFor(() => {
		expect((screen.getByRole('checkbox', { name: '公开模型' }) as HTMLInputElement).checked).toBe(
			true
		);
	});
	const select = screen.getByRole('combobox', { name: '推荐模型' }) as HTMLSelectElement;
	expect(select.value).toBe('');
	expect([...select.options].map((option) => option.value)).toEqual(['', 'public-model']);
	await fireEvent.change(select, { target: { value: 'public-model' } });
	await fireEvent.click(screen.getByRole('button', { name: '保存教学模型' }));
	expect(teachingApi).toHaveBeenLastCalledWith('/admin/teaching-models', 'PUT', {
		expected_snapshot: 'snapshot',
		replacements: {},
		model_ids: ['public-model'],
		recommended_model_id: 'public-model'
	});
});

test('停用在用模型须指定替代项；仅调整推荐不会替换作业', async () => {
	vi.mocked(teachingApi).mockResolvedValue({
		snapshot: 'before',
		options: [publicModel, { id: 'next', name: '新模型' }],
		policy: { model_ids: ['public-model', 'next'], recommended_model_id: 'next' },
		assignments: [{ id: 'a', classroom: '16班', title: '论证', model_id: 'public-model' }]
	});
	render(TeachingModels, { context });
	await screen.findByText('16班 · 论证');
	const save = screen.getByRole('button', { name: '保存教学模型' }) as HTMLButtonElement;
	await fireEvent.click(screen.getByRole('checkbox', { name: '公开模型' }));
	expect(save.disabled).toBe(true);
	await fireEvent.change(screen.getByRole('combobox', { name: '替换这些作业的模型' }), {
		target: { value: 'next' }
	});
	await fireEvent.click(save);
	expect(teachingApi).toHaveBeenLastCalledWith('/admin/teaching-models', 'PUT', {
		expected_snapshot: 'before',
		model_ids: ['next'],
		recommended_model_id: 'next',
		replacements: { 'public-model': 'next' }
	});
});

test('没有公开模型时说明应先到模型设置公开', async () => {
	vi.mocked(teachingApi).mockResolvedValue({ options: [], assignments: [], snapshot: 'empty', policy: { model_ids: ['missing'] } });
	render(TeachingModels, { context });
	await screen.findByText('missing');
	expect(screen.queryByRole('checkbox')).toBeNull();
	expect(
		screen.getByText('No public models available. Make a model public in Model Settings first.')
	).toBeTruthy();
});
