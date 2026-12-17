// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import Page from './+page.svelte';

const { api, action, gotoMock } = vi.hoisted(() => ({
	api: vi.fn(),
	action: vi.fn(),
	gotoMock: vi.fn(async () => {})
}));

vi.mock('$app/stores', async () => ({
	page: (await import('svelte/store')).readable({
		params: { preparationId: 'prep' },
		url: new URL('http://localhost/teacher/preparations/prep/trial')
	})
}));
vi.mock('svelte/transition', () => ({ fade: () => ({ duration: 0 }) }));
vi.mock('$lib/utils/transitions', () => ({ flyAndScale: () => ({ duration: 0 }) }));
vi.mock('focus-trap', () => ({
	createFocusTrap: () => ({ activate() {}, deactivate() {}, pause() {}, unpause() {} })
}));
vi.mock('$app/navigation', () => ({ goto: gotoMock }));
vi.mock('$lib/components/education/WritingEditor.svelte', () =>
	import('$lib/components/education/test-fixtures/WritingEditor.svelte')
);
vi.mock('$lib/apis/education/teaching', async (original) => ({
	...(await original<typeof import('$lib/apis/education/teaching')>()),
	teachingApi: api,
	trialAction: action
}));

const ai = {
	prompt: 'original prompt',
	model_id: 'A',
	thinking: 'model_default' as const,
	template_version: 1,
	web_search: false
};
const payload = {
	comparison_mode: 'models' as const,
	title: '论证段落练习',
	description: '请检查论点与论据的衔接',
	candidates: [ai],
	sample: '',
	image_reading_enabled: true
};
const baseTrial = {
	id: 'trial-1',
	preparation_id: 'prep',
	sequence: 1,
	config: { title: payload.title, description: payload.description, ai },
	state: {
		draft: '这是一篇足够长的学生初稿样稿。',
		baseline: '这是一篇足够长的学生初稿样稿。',
		image_reading_enabled: true,
		dialogue: [{ role: 'assistant', content: '初读反馈：你的中心论点清晰。' }],
		status: 'active',
		running_event_id: null
	},
	events: [
		{
			id: 'ev-1',
			sequence: 1,
			action: 'confirm',
			state: {
				draft: '这是一篇足够长的学生初稿样稿。',
				baseline: '这是一篇足够长的学生初稿样稿。',
				image_reading_enabled: true,
				dialogue: [{ role: 'assistant', content: '初读反馈：你的中心论点清晰。' }],
				status: 'active',
				running_event_id: null
			},
			call: { status: 'ready', purpose: 'first_read' }
		}
	]
};

const context = new Map([
	[
		'i18n',
		readable({
			t: (key: string, options?: Record<string, unknown>) =>
				options ? key.replace(/\{\{(\w+)\}\}/g, (_, k) => String(options[k] ?? '')) : key
		})
	]
]);

beforeEach(() => {
	api.mockReset();
	action.mockReset();
	gotoMock.mockReset();
	api.mockImplementation(async (path, method, body) => {
		if (path === '/teacher/teaching-preparations/prep')
			return {
				id: 'prep',
				revision: 1,
				assignment_id: null,
				published: null,
				payload: {
					assignment: {
						title: payload.title,
						description: payload.description,
						draft_min_chars: 0
					},
					ai
				}
			};
		if (path === '/teacher/teaching-models')
			return {
				models: ['A', 'B'].map((id) => ({
					id,
					name: 'Model ' + id,
					capabilities: { reasoning: true },
					thinking_support: {}
				})),
				search_available: false
			};
		if (path === '/teacher/teaching-workbenches')
			return {
				id: 'work',
				preparation_id: 'prep',
				seed_trial_id: '',
				revision: 1,
				payload: structuredClone(payload)
			};
		if (path === '/teacher/teaching-workbenches/work' && method === 'PUT')
			return {
				id: 'work',
				preparation_id: 'prep',
				seed_trial_id: '',
				revision: 2,
				payload: body.payload
			};
		if (path === '/teacher/teaching-workbenches/work/comparisons' && (!method || method === 'GET'))
			return [];
		if (path === '/teacher/saved-teaching-plans' && (!method || method === 'GET')) return [];
		throw new Error('unexpected ' + method + ' ' + path);
	});
});

afterEach(() => {
	vi.restoreAllMocks();
	cleanup();
});

test('首次进入按 preparation_id 直接打开单方案工作台，不创建空 seed trial', async () => {
	render(Page, { context });
	await screen.findByText('以真实学生视角预演 AI 辅导');
	expect(api).toHaveBeenCalledWith('/teacher/teaching-workbenches', 'POST', {
		preparation_id: 'prep'
	});
	expect(api.mock.calls.some(([p]) => p === '/teacher/teaching-trials')).toBe(false);
	expect(screen.getByRole('button', { name: '确认样稿并开始 AI 初读' })).toBeTruthy();
});

test('一步应用试教列到本作业，直接调用 adopt 并返回作业设置', async () => {
	const original = api.getMockImplementation()!;
	api.mockImplementation(async (path, method, body) => {
		if (path === '/teacher/teaching-workbenches/work/comparisons' && (!method || method === 'GET'))
			return [
				{
					id: 'grp-1',
					workbench_id: 'work',
					created_at: 100,
					payload: { ...payload, sample: baseTrial.state.draft },
					trials: [structuredClone(baseTrial)]
				}
			];
		if (path === '/teacher/teaching-preparations/prep/adopt' && method === 'POST')
			return { id: 'prep', revision: 2, published: null, payload: { assignment: {}, ai } };
		return original(path, method, body);
	});

	render(Page, { context });
	await screen.findByText('初读反馈：你的中心论点清晰。');
	await fireEvent.click(screen.getByRole('button', { name: '应用到本作业' }));
	await screen.findByText('应用此配置到当前作业');
	await fireEvent.click(screen.getByRole('button', { name: '确认应用并返回作业' }));

	await waitFor(() =>
		expect(api).toHaveBeenCalledWith(
			'/teacher/teaching-preparations/prep/adopt',
			'POST',
			expect.objectContaining({
				expected_revision: 1,
				trial_id: 'trial-1',
				include_task: true
			})
		)
	);
	expect(gotoMock).toHaveBeenCalledWith('/teacher/assignments/new?preparation=prep');
});

test('修改样稿后允许空输入直接发送预设复看请求', async () => {
	const original = api.getMockImplementation()!;
	const updated = structuredClone(baseTrial);
	api.mockImplementation(async (path, method, body) => {
		if (path === '/teacher/teaching-workbenches/work/comparisons' && (!method || method === 'GET'))
			return [
				{
					id: 'grp-1',
					workbench_id: 'work',
					created_at: 100,
					payload: { ...payload, sample: baseTrial.state.draft },
					trials: [structuredClone(baseTrial)]
				}
			];
		if (path === '/teacher/teaching-trials/trial-1') return updated;
		return original(path, method, body);
	});
	action.mockImplementation(async () => {});

	await render(Page, { context });
	await screen.findByText('初读反馈：你的中心论点清晰。');
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '这是一篇修改后的学生样稿，补充了新的论据。' }
	});
	const reviewButton = await screen.findByRole('button', { name: '发送复看' });
	await fireEvent.click(reviewButton);

	await waitFor(() =>
		expect(action).toHaveBeenCalledWith(
			'trial-1',
			expect.objectContaining({
				action: 'coaching_chat',
				text: '我修改了稿件，请看看这次修改。'
			}),
			expect.any(Function),
			expect.any(AbortSignal)
		)
	);
});

test('多模型泳道折叠与提示词 A/B 切换正常工作', async () => {
	const table = '诊断表格\n| 要素 | 评分 |\n| 观点 | 合格 |\n| 理由 | 不合格 |';
	const first = {
		...structuredClone(baseTrial),
		state: { ...baseTrial.state, dialogue: [{ role: 'assistant', content: table }] }
	};
	const second = {
		...structuredClone(baseTrial),
		id: 'trial-2',
		config: { ...baseTrial.config, ai: { ...ai, model_id: 'B' } },
		state: { ...baseTrial.state, dialogue: [{ role: 'assistant', content: '模型 B 的反馈' }] }
	};
	const multiPayload = {
		...payload,
		sample: baseTrial.state.draft,
		candidates: [ai, { ...ai, model_id: 'B' }]
	};
	const original = api.getMockImplementation()!;
	api.mockImplementation(async (path, method, body) => {
		if (path === '/teacher/teaching-workbenches/work/comparisons' && (!method || method === 'GET'))
			return [
				{
					id: 'grp-1',
					workbench_id: 'work',
					created_at: 100,
					payload: multiPayload,
					trials: [first, second]
				}
			];
		return original(path, method, body);
	});

	render(Page, { context });
	await screen.findByRole('table');
	expect(screen.getByText('模型 B 的反馈')).toBeTruthy();

	await fireEvent.click(screen.getByRole('button', { name: '收起 Model A' }));
	expect(screen.queryByRole('table')).toBeNull();
	expect(screen.getByText('模型 B 的反馈')).toBeTruthy();

	await fireEvent.click(screen.getByRole('button', { name: '展开 Model A' }));
	expect(screen.getByRole('table')).toBeTruthy();
});

test('融合配置触发器贴合展开抽屉，支持收起与 Esc 关闭，且多模型对比无重复主按钮', async () => {
	const { container } = render(Page, { context });
	await screen.findByText('以真实学生视角预演 AI 辅导');

	const trigger = screen.getByRole('button', { name: /调整配置/ });
	expect(trigger.getAttribute('aria-expanded')).toBe('false');
	expect(container.querySelector('#trial-config-drawer')).toBeNull();

	await fireEvent.click(trigger);
	expect(trigger.getAttribute('aria-expanded')).toBe('true');
	expect(container.querySelector('#trial-config-drawer')).toBeTruthy();

	// 作业语境在已有题目与要求时默认折叠，点击展开修改
	expect(screen.queryByLabelText('作业题目')).toBeNull();
	await fireEvent.click(screen.getByRole('button', { name: '修改题目与要求' }));
	expect(screen.getByLabelText('作业题目')).toBeTruthy();
	expect(screen.getByLabelText('作业要求')).toBeTruthy();

	// 切换到多模型对比模式：展开抽屉时全屏仅有一个「开始并行测试」主按钮
	await fireEvent.click(screen.getByRole('tab', { name: '多模型对比' }));
	expect(screen.getAllByRole('button', { name: '开始并行测试' })).toHaveLength(1);

	// 点击收起按钮关闭
	await fireEvent.click(screen.getByRole('button', { name: '收起' }));
	expect(container.querySelector('#trial-config-drawer')).toBeNull();

	// 再次打开并按 Escape 关闭
	await fireEvent.click(trigger);
	expect(container.querySelector('#trial-config-drawer')).toBeTruthy();
	await fireEvent.keyDown(window, { key: 'Escape' });
	expect(container.querySelector('#trial-config-drawer')).toBeNull();
});

function mockWorkbenchHeaderBottom(viewportHeight: number, headerBottom: number) {
	vi.spyOn(window, 'innerHeight', 'get').mockReturnValue(viewportHeight);
	const originalRect = HTMLElement.prototype.getBoundingClientRect;
	vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
		this: HTMLElement
	) {
		if (this.tagName === 'HEADER' && this.classList.contains('sticky')) {
			return {
				x: 0,
				y: 0,
				top: 0,
				left: 0,
				right: 390,
				bottom: headerBottom,
				width: 390,
				height: 80,
				toJSON: () => ({})
			} as DOMRect;
		}
		return originalRect.call(this);
	});
}

test('配置抽屉按粘性顶栏底边动态计算 max-height，避免多模型对比时底部按钮被裁出视口', async () => {
	mockWorkbenchHeaderBottom(800, 290);
	const { container } = render(Page, { context });
	await screen.findByText('以真实学生视角预演 AI 辅导');

	await fireEvent.click(screen.getByRole('button', { name: /调整配置/ }));
	await fireEvent.click(screen.getByRole('tab', { name: '多模型对比' }));

	await waitFor(() => {
		const drawer = container.querySelector('#trial-config-drawer') as HTMLElement | null;
		expect(drawer).toBeTruthy();
		expect(drawer!.className).toContain('absolute');
		expect(drawer!.style.maxHeight).toBe('510px');
	});
	expect(screen.getByRole('button', { name: '收起' })).toBeTruthy();
	expect(screen.getByRole('button', { name: '暂存配置' })).toBeTruthy();
	expect(screen.getByRole('button', { name: '开始并行测试' })).toBeTruthy();
});

test('窄屏剩余高度不足时配置抽屉自动切换为全屏贴合层并支持顶部关闭', async () => {
	mockWorkbenchHeaderBottom(640, 340);
	const { container } = render(Page, { context });
	await screen.findByText('以真实学生视角预演 AI 辅导');

	await fireEvent.click(screen.getByRole('button', { name: /调整配置/ }));

	await waitFor(() => {
		const drawer = container.querySelector('#trial-config-drawer') as HTMLElement | null;
		expect(drawer).toBeTruthy();
		expect(drawer!.className).toContain('fixed');
		expect(drawer!.style.height).toBe('640px');
	});

	const closeBtn = screen.getByRole('button', { name: 'Close' });
	await fireEvent.click(closeBtn);
	expect(container.querySelector('#trial-config-drawer')).toBeNull();
});

test('单方案完成后切到多模型对比时沿用 A 的初读结果，仅对新增模型 B 发起初读', async () => {
	const original = api.getMockImplementation()!;
	const reusedA = {
		...structuredClone(baseTrial),
		id: 'trial-a-reused',
		events: [
			{
				...structuredClone(baseTrial.events[0]),
				call: {
					...structuredClone(baseTrial.events[0].call),
					reused_from_trial_id: 'trial-1',
					reused_from_event_id: 'ev-1'
				}
			}
		]
	};
	const freshB = {
		id: 'trial-b-fresh',
		preparation_id: 'prep',
		sequence: 0,
		config: {
			title: payload.title,
			description: payload.description,
			ai: { ...ai, model_id: 'B' }
		},
		state: {
			draft: baseTrial.state.draft,
			baseline: null,
			image_reading_enabled: true,
			dialogue: [],
			status: 'draft',
			running_event_id: null
		},
		events: []
	};

	api.mockImplementation(async (path, method, body) => {
		if (path === '/teacher/teaching-workbenches/work/comparisons' && (!method || method === 'GET'))
			return [
				{
					id: 'grp-1',
					workbench_id: 'work',
					created_at: 100,
					payload: { ...payload, sample: baseTrial.state.draft },
					trials: [structuredClone(baseTrial)]
				}
			];
		if (path === '/teacher/teaching-workbenches/work/comparisons' && method === 'POST') {
			return {
				id: 'grp-2',
				workbench_id: 'work',
				created_at: 200,
				payload: {
					...payload,
					sample: baseTrial.state.draft,
					candidates: [ai, { ...ai, model_id: 'B' }]
				},
				trials: [structuredClone(reusedA), structuredClone(freshB)]
			};
		}
		if (path === '/teacher/teaching-trials/trial-b-fresh') {
			return {
				...structuredClone(freshB),
				sequence: 1,
				state: {
					...freshB.state,
					baseline: baseTrial.state.draft,
					dialogue: [{ role: 'assistant', content: '模型 B 的初读反馈' }],
					status: 'active'
				},
				events: [
					{
						id: 'ev-b-1',
						sequence: 1,
						action: 'confirm',
						state: {
							...freshB.state,
							baseline: baseTrial.state.draft,
							dialogue: [{ role: 'assistant', content: '模型 B 的初读反馈' }],
							status: 'active'
						},
						call: { status: 'ready', purpose: 'first_read' }
					}
				]
			};
		}
		return original(path, method, body);
	});
	action.mockImplementation(async () => {});

	render(Page, { context });
	await screen.findByText('初读反馈：你的中心论点清晰。');

	await fireEvent.click(screen.getByRole('tab', { name: '多模型对比' }));
	await screen.findByText(/将沿用已完成的 Model A 初读结果，仅生成新增 1 项/);
	const runBtn = screen.getByRole('button', { name: '仅测试新增 1 个模型' });
	await fireEvent.click(runBtn);

	await waitFor(() =>
		expect(api).toHaveBeenCalledWith(
			'/teacher/teaching-workbenches/work/comparisons',
			'POST',
			expect.objectContaining({
				reuse_trial_ids: ['trial-1']
			})
		)
	);
	await waitFor(() =>
		expect(action).toHaveBeenCalledWith(
			'trial-b-fresh',
			expect.objectContaining({ action: 'confirm', text: baseTrial.state.draft }),
			expect.any(Function),
			expect.any(AbortSignal)
		)
	);
	expect(action.mock.calls.some(([id]) => id === 'trial-a-reused')).toBe(false);
	expect(screen.getByText('沿用初读')).toBeTruthy();
});

test('点击「重新初读」时强制全量重新生成，不传递 reuse_trial_ids', async () => {
	const original = api.getMockImplementation()!;
	const freshA = {
		...structuredClone(baseTrial),
		id: 'trial-a-fresh',
		sequence: 0,
		state: {
			draft: baseTrial.state.draft,
			baseline: null,
			image_reading_enabled: true,
			dialogue: [],
			status: 'draft',
			running_event_id: null
		},
		events: []
	};

	api.mockImplementation(async (path, method, body) => {
		if (path === '/teacher/teaching-workbenches/work/comparisons' && (!method || method === 'GET'))
			return [
				{
					id: 'grp-1',
					workbench_id: 'work',
					created_at: 100,
					payload: { ...payload, sample: baseTrial.state.draft },
					trials: [structuredClone(baseTrial)]
				}
			];
		if (path === '/teacher/teaching-workbenches/work/comparisons' && method === 'POST') {
			return {
				id: 'grp-2',
				workbench_id: 'work',
				created_at: 200,
				payload: { ...payload, sample: baseTrial.state.draft },
				trials: [structuredClone(freshA)]
			};
		}
		if (path === '/teacher/teaching-trials/trial-a-fresh') {
			return { ...structuredClone(baseTrial), id: 'trial-a-fresh' };
		}
		return original(path, method, body);
	});
	action.mockImplementation(async () => {});

	render(Page, { context });
	await screen.findByText('初读反馈：你的中心论点清晰。');

	await fireEvent.click(screen.getByRole('button', { name: '重新初读' }));
	await waitFor(() =>
		expect(api).toHaveBeenCalledWith(
			'/teacher/teaching-workbenches/work/comparisons',
			'POST',
			expect.not.objectContaining({ reuse_trial_ids: expect.anything() })
		)
	);
	await waitFor(() =>
		expect(action).toHaveBeenCalledWith(
			'trial-a-fresh',
			expect.objectContaining({ action: 'confirm' }),
			expect.any(Function),
			expect.any(AbortSignal)
		)
	);
});
