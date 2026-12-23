// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { readable, type Writable } from 'svelte/store';
import { tick } from 'svelte';
import { page } from '$app/stores';
import { goto } from '$app/navigation';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';

const api = vi.hoisted(() => ({
	submitDraftBaseline: vi.fn(),
	resetDraftBaseline: vi.fn(),
	getRevisionReadings: vi.fn(),
	requestRevisionReading: vi.fn(),
	getWritingProcessSummary: vi.fn(),
	getPendingWritingDraft: vi.fn(),
	savePendingWritingDraft: vi.fn(),
	teachingApi: vi.fn(),
	autosaveWritingSession: vi.fn(),
	createWritingVersion: vi.fn(),
	createEditorOperations: vi.fn(),
	createProvenanceSegments: vi.fn(),
	setWritingSessionActiveChat: vi.fn()
}));
const sidebar = vi.hoisted(() => ({
	refreshFolderChatLists: vi.fn(),
	refreshChatList: vi.fn()
}));
const chatApi = vi.hoisted(() => ({ getChatById: vi.fn() }));
vi.mock('$lib/apis/chats', () => chatApi);
vi.mock('$lib/apis/education', async (importOriginal) => ({
	...(await importOriginal<typeof import('$lib/apis/education')>()),
	...api
}));
vi.mock('$lib/apis/education/teaching', () => ({ teachingApi: api.teachingApi }));
vi.mock('$lib/stores', async () => {
	const { writable } = await import('svelte/store');
	return {
		user: writable({ id: 'student-1' }),
		config: writable({}),
		models: writable([]),
		selectedFolder: writable(null)
	};
});
vi.mock('$app/stores', async () => {
	const { writable } = await import('svelte/store');
	return { page: writable({ url: new URL('http://localhost/assignments/assignment-1/write') }) };
});
vi.mock('$app/navigation', () => ({ goto: vi.fn() }));
vi.mock('$lib/stores/chatList', () => sidebar);
vi.mock('svelte-sonner', () => ({ toast: { error: vi.fn(), info: vi.fn(), success: vi.fn() } }));
vi.mock('$lib/components/chat/Chat.svelte', () => import('./test-fixtures/WorkspaceChat.svelte'));
vi.mock('./WritingEditor.svelte', () => import('./test-fixtures/WritingEditor.svelte'));
vi.mock('./TextImportActions.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./ReviewResultCard.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./WritingComposition.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./SubmissionHistoryModal.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./AssignmentBrief.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./EduDataNotice.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./ChallengeDialog.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./ChallengeChecklist.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./ReflectionAnswerForm.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./EditorImportDialog.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));
vi.mock('./ThinkingSwitch.svelte', () => import('./test-fixtures/WorkspaceEmpty.svelte'));

import { toast } from 'svelte-sonner';
import WritingWorkspaceShell from './WritingWorkspaceShell.svelte';
import { READING_STALL_MS } from './reading-watchdog';
import { createWritingBackup } from '$lib/utils/writing-backup';
import { textDocument } from '$lib/utils/writing-document';

const context = new Map([['i18n', readable({ t: (key: string) => key })]]);
const draft = '确认后的初稿。'.repeat(40);
const draftJson = {
	type: 'doc',
	content: [{ type: 'paragraph', content: [{ type: 'text', text: draft }] }]
};
const workspace = (confirmed = false) => ({
	initial_state: {
		teaching_summary: { revision: 1 },
		pending_draft: confirmed
			? null
			: { content_json: { type: 'doc', content: [] }, materials: [], revision: 0 },
		readings: confirmed ? [{ purpose: 'first_read', status: 'ready' }] : [],
		challenge: null
	},
	assignment: { id: 'assignment-1', task_mode: 'revise_argument', reflection_questions: [] },
	writing_session: {
		id: 'session-1',
		owner_user_id: 'student-1',
		draft_baseline_at: confirmed ? 1 : null,
		draft_baseline_text: confirmed ? draft : ''
	},
	project: { id: 'project-1' },
	note: { data: { content: { json: confirmed ? draftJson : null, md: confirmed ? draft : '' } } }
});

function deferred<T>() {
	let resolve!: (value: T) => void;
	let reject!: (reason: Error) => void;
	const promise = new Promise<T>((res, rej) => {
		resolve = res;
		reject = rej;
	});
	return { promise, resolve, reject };
}

beforeEach(() => {
	localStorage.clear();
	(page as unknown as Writable<{ url: URL }>).set({
		url: new URL('http://localhost/assignments/assignment-1/write')
	});
	sidebar.refreshFolderChatLists.mockResolvedValue(undefined);
	chatApi.getChatById.mockResolvedValue({ id: 'chat-1' });
	api.autosaveWritingSession.mockResolvedValue({ ok: true });
	api.createWritingVersion.mockResolvedValue({ id: 'version-1' });
	api.createEditorOperations.mockResolvedValue([]);
	api.createProvenanceSegments.mockResolvedValue([]);
	api.getPendingWritingDraft.mockResolvedValue({
		content_json: { type: 'doc', content: [] },
		materials: [],
		revision: 0
	});
	api.savePendingWritingDraft.mockResolvedValue({ revision: 1 });
	api.teachingApi.mockResolvedValue({ revision: 1 });
	api.getWritingProcessSummary.mockResolvedValue({ clarification_answered_count: 0 });
	api.submitDraftBaseline.mockResolvedValue({ id: 'session-1' });
	api.getRevisionReadings.mockResolvedValue([]);
});
afterEach(() => {
	cleanup();
	vi.unstubAllGlobals();
	vi.resetAllMocks();
	vi.useRealTimers();
	sessionStorage.clear();
});

test('配置了追问对话模型时，工作区展示当前对话模型名称', async () => {
	const data = workspace(true);
	const summary = { revision: 1, follow_up: { id: 'model-B', name: '更快的追问模型' } };
	data.initial_state.teaching_summary = summary;
	render(WritingWorkspaceShell, { props: { loadWorkspace: async () => data }, context });
	await screen.findByRole('button', { name: 'Withdraw first draft' });
	expect(screen.getByText(/更快的追问模型/)).toBeTruthy();
});

test('学生打开已更新辅导配置的作业时不展示更新提醒或修改说明', async () => {
	const data = workspace(true);
	const summary = { revision: 2, change_summary: '辅导线路切换说明' };
	data.initial_state.teaching_summary = summary;
	render(WritingWorkspaceShell, { props: { loadWorkspace: async () => data }, context });
	await screen.findByRole('button', { name: 'Withdraw first draft' });
	expect(screen.queryByText(/老师更新了 AI 辅导方式/)).toBeNull();
	expect(screen.queryByText(summary.change_summary, { exact: false })).toBeNull();
});

async function confirmDraft() {
	await waitFor(() =>
		expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).readOnly).toBe(false)
	);
	await fireEvent.input(
		screen.getByPlaceholderText('Paste your first draft here, or drop a file in'),
		{ target: { value: draft } }
	);
	await fireEvent.click(screen.getByText('Confirm this is my first draft'));
}

test.each([
	{ width: 1280, mode: 'revise_argument' },
	{ width: 375, mode: 'revise_argument' }
])('$mode 可直接查看撤回后果，取消保留稿件，确认后才返回初稿步骤', async ({ width, mode }) => {
	vi.stubGlobal('innerWidth', width);
	const data = workspace(true);
	data.assignment.task_mode = mode;
	const loadWorkspace = vi.fn().mockResolvedValueOnce(data).mockResolvedValue(workspace());
	render(WritingWorkspaceShell, { props: { loadWorkspace }, context });
	const withdraw = await screen.findByRole('button', { name: 'Withdraw first draft' });
	await fireEvent.click(withdraw);
	const dialog = await screen.findByRole('dialog', { name: 'Withdraw first draft and start over' });
	expect(within(dialog).getByText('Your confirmed first draft and current text')).toBeTruthy();
	expect(within(dialog).getByText('All edits and saved versions')).toBeTruthy();
	expect(within(dialog).getByText('AI reading feedback and the entire conversation')).toBeTruthy();
	expect(within(dialog).getByRole('list').previousElementSibling?.textContent?.trim()).toBe(
		'Withdrawing means starting this assignment from scratch and permanently losing all your progress.'
	);
	await fireEvent.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
	expect(screen.queryByRole('dialog')).toBeNull();
	expect(api.resetDraftBaseline).not.toHaveBeenCalled();
	expect(loadWorkspace).toHaveBeenCalledTimes(1);

	let draftPanel: HTMLElement = document.body;
	if (width < 1024) {
		await fireEvent.click(screen.getByRole('button', { name: /Assignment Content/ }));
		draftPanel = await screen.findByRole('dialog', { name: 'Assignment Writing' });
	}
	const editor = within(draftPanel).getByTestId('workspace-editor') as HTMLTextAreaElement;
	expect(editor.value).toBe(JSON.stringify(draftJson));
	await fireEvent.click(within(draftPanel).getByRole('button', { name: 'Withdraw first draft' }));
	const confirm = screen.getByRole('button', { name: 'Confirm withdrawal' });
	const request = deferred<void>();
	api.resetDraftBaseline.mockReturnValueOnce(request.promise);
	await fireEvent.click(confirm);
	expect((confirm as HTMLButtonElement).disabled).toBe(true);
	expect(api.resetDraftBaseline).toHaveBeenCalledTimes(1);
	expect(api.resetDraftBaseline).toHaveBeenCalledWith(localStorage.token, 'session-1');
	request.resolve();
	expect(
		await screen.findByPlaceholderText('Paste your first draft here, or drop a file in')
	).toBeTruthy();
	expect(screen.queryByRole('button', { name: 'Withdraw first draft' })).toBeNull();
});

test.each(['submitted', 'returned'])('交过的作业不能撤回初稿（%s）', async (status) => {
	const data = workspace(true);
	render(WritingWorkspaceShell, {
		props: {
			loadWorkspace: async () => ({
				...data,
				writing_session: {
					...data.writing_session,
					status: status === 'returned' ? 'draft' : status
				},
				review: status === 'returned' ? { review_status: 'returned' } : null
			})
		},
		context
	});
	await screen.findByTestId('workspace-editor');
	expect(screen.queryByRole('button', { name: 'Withdraw first draft' })).toBeNull();
});

test('撤回失败时弹窗提示错误，未保存的修改仍可保存', async () => {
	api.resetDraftBaseline.mockRejectedValueOnce(new Error('Withdrawal failed'));
	await openWriting();
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '刚刚改写的正文' }
	});
	await fireEvent.click(screen.getByRole('button', { name: 'Withdraw first draft' }));
	const dialog = await screen.findByRole('dialog', { name: 'Withdraw first draft and start over' });
	await fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm withdrawal' }));
	expect((await within(dialog).findByRole('alert')).textContent).toContain('Withdrawal failed');
	await fireEvent.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
	await waitFor(() => expect(api.createEditorOperations).toHaveBeenCalled(), { timeout: 2500 });
	expect(api.autosaveWritingSession.mock.calls[0][2].content_text).toBe('刚刚改写的正文');
});

test.each([false, true])('past-due writing stays editable unless graded (%s)', async (graded) => {
	const data = {
		...workspace(true),
		assignment: { id: 'assignment-1', task_mode: 'from_scratch', reflection_questions: [] },
		effective_due_at: 1,
		review: graded ? { review_status: 'reviewed' } : null
	};
	render(WritingWorkspaceShell, {
		props: { loadWorkspace: vi.fn().mockResolvedValue(data) },
		context
	});
	const editor = (await screen.findByTestId('workspace-editor')) as HTMLTextAreaElement;
	expect(editor.readOnly).toBe(graded);
	if (graded) {
		expect(screen.queryByRole('button', { name: 'Submit Assignment' })).toBeNull();
	} else {
		expect(
			(screen.getByRole('button', { name: 'Submit Assignment' }) as HTMLButtonElement).disabled
		).toBe(false);
		expect(
			screen.getByText(
				'You can still write and submit. Your teacher will see a late submission label.'
			)
		).toBeTruthy();
		await fireEvent.input(editor, { target: { value: 'Late draft edits' } });
		await fireEvent.click(screen.getByText('Test send'));
		await waitFor(() => expect(api.autosaveWritingSession).toHaveBeenCalled());
		expect(await screen.findByText('Test sent')).toBeTruthy();
	}
});

function expectWaitingWithDraft() {
	const editor = screen.getByTestId('workspace-editor') as HTMLTextAreaElement;
	expect(editor.value).toBe(JSON.stringify(draftJson));
	expect(editor.readOnly).toBe(true);
	expect(screen.getByTestId('workspace-chat').getAttribute('aria-busy')).toBe('true');
	expect(
		(screen.getByText('Submit Assignment').closest('button') as HTMLButtonElement).disabled
	).toBe(true);
}

test.each(['revise_argument'])('%s 确认初稿后启动初读，失败保留原稿并可重试', async (mode) => {
	const reading = deferred<void>();
	api.requestRevisionReading.mockReturnValueOnce(reading.promise);
	const pending = workspace();
	pending.assignment.task_mode = mode;
	const confirmed = workspace(true);
	confirmed.assignment.task_mode = mode;
	confirmed.initial_state.readings = [];
	render(WritingWorkspaceShell, {
		props: {
			loadWorkspace: vi.fn().mockResolvedValueOnce(pending).mockResolvedValueOnce(confirmed)
		},
		context
	});
	await confirmDraft();
	await waitFor(() => expect(api.requestRevisionReading).toHaveBeenCalledOnce());
	expectWaitingWithDraft();
	reading.reject(new Error('Model unavailable'));
	await waitFor(() =>
		expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).readOnly).toBe(false)
	);
	expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).value).toBe(
		JSON.stringify(draftJson)
	);
	expect(api.getPendingWritingDraft).not.toHaveBeenCalled();
	expect(api.teachingApi).not.toHaveBeenCalled();
	const submitButton = screen.getByRole('button', {
		name: 'Submit Assignment'
	}) as HTMLButtonElement;
	expect(submitButton.disabled).toBe(true);
	api.getRevisionReadings.mockResolvedValue([{ purpose: 'first_read', status: 'ready' }]);
	await fireEvent.click(screen.getByRole('button', { name: '重试初读' }));
	await waitFor(() => expect(submitButton.disabled).toBe(false));
	expect(api.requestRevisionReading).toHaveBeenCalledTimes(2);
});

async function openWriting() {
	api.getRevisionReadings.mockResolvedValue([{ purpose: 'first_read', status: 'ready' }]);
	const result = render(WritingWorkspaceShell, {
		props: { loadWorkspace: vi.fn().mockResolvedValue(workspace(true)) },
		context
	});
	await waitFor(() =>
		expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).readOnly).toBe(false)
	);
	return result;
}

test.each(['from_scratch', 'revise_argument'])(
	'打开 %s 作业后同步侧栏项目，不依赖发送消息',
	async (taskMode) => {
		const tree = deferred<void>();
		sidebar.refreshFolderChatLists.mockReturnValueOnce(tree.promise);
		const data = workspace();
		data.assignment.task_mode = taskMode;
		render(WritingWorkspaceShell, {
			props: { loadWorkspace: vi.fn().mockResolvedValue(data) },
			context
		});
		await waitFor(() =>
			expect(sidebar.refreshFolderChatLists).toHaveBeenCalledWith('project-1', null)
		);
		expect(sidebar.refreshFolderChatLists).not.toHaveBeenCalledWith(null);
		tree.resolve();
		await tick();
		expect(sidebar.refreshFolderChatLists).toHaveBeenCalledTimes(1);
	}
);

test('重入没有初读的确认稿也不调用模型', async () => {
	const data = workspace(true);
	data.initial_state.readings = [];
	render(WritingWorkspaceShell, {
		props: { loadWorkspace: vi.fn().mockResolvedValue(data) },
		context
	});
	await screen.findByTestId('workspace-editor');
	expect(api.requestRevisionReading).not.toHaveBeenCalled();
	expect(api.getRevisionReadings).not.toHaveBeenCalled();
});

test('已批改作业仍显示唯一对话，同页点击作业入口后继续原对话', async () => {
	const setUrl = (suffix = '') =>
		(page as unknown as Writable<{ url: URL }>).set({
			url: new URL(`http://localhost/assignments/assignment-1/write${suffix}`)
		});
	api.getRevisionReadings.mockResolvedValue([{ purpose: 'first_read', status: 'ready' }]);
	render(WritingWorkspaceShell, {
		props: {
			projectBaseUrl: '/assignments/assignment-1/write',
			loadWorkspace: vi.fn().mockResolvedValue({
				...workspace(true),
				writing_session: { ...workspace(true).writing_session, active_chat_id: 'chat-1' },
				review: { review_status: 'reviewed' }
			})
		},
		context
	});
	await waitFor(() =>
		expect(screen.getByTestId('workspace-chat').getAttribute('data-initial-chat-id')).toBe('chat-1')
	);
	expect(sidebar.refreshFolderChatLists).toHaveBeenCalledWith('project-1', { id: 'chat-1' });
	setUrl('?chat=chat-1');
	await tick();
	vi.mocked(goto).mockClear();
	setUrl();
	await waitFor(() =>
		expect(screen.getByTestId('workspace-chat').getAttribute('data-chat-id')).toBe('chat-1')
	);
	expect(goto).not.toHaveBeenCalled();
	expect(chatApi.getChatById).not.toHaveBeenCalled();
	expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).readOnly).toBe(true);
	expect(api.requestRevisionReading).not.toHaveBeenCalled();
});

test.each(['ready', 'failed', 'running'])(
	'聚合状态恢复原稿与原对话，无重复读取或初读（%s）',
	async (status) => {
		const response = deferred<any>();
		render(WritingWorkspaceShell, { props: { loadWorkspace: () => response.promise }, context });
		expect(screen.queryByTestId('workspace-chat')).toBeNull();
		expect(screen.getByRole('status').textContent).toContain('Loading...');
		const data = workspace(true);
		data.initial_state.readings = [{ purpose: 'first_read', status }];
		response.resolve({ ...data, active_chat_id: 'chat-1' });
		const editor = (await screen.findByTestId('workspace-editor')) as HTMLTextAreaElement;
		await waitFor(() => expect(editor.readOnly).toBe(status === 'running'));
		expect(editor.value).toBe(JSON.stringify(draftJson));
		expect(screen.getByTestId('workspace-chat').getAttribute('data-initial-chat-id')).toBe(
			'chat-1'
		);
		expect(api.requestRevisionReading).not.toHaveBeenCalled();
		expect(api.getRevisionReadings).not.toHaveBeenCalled();
		expect(api.teachingApi).not.toHaveBeenCalled();
		expect(api.getPendingWritingDraft).not.toHaveBeenCalled();
	}
);

test('关键恢复失败不挂载空稿、不启动模型；离开后的响应不更新侧栏', async () => {
	const response = deferred<any>();
	const view = render(WritingWorkspaceShell, {
		props: { loadWorkspace: () => response.promise },
		context
	});
	view.unmount();
	response.resolve(workspace(true));
	await tick();
	expect(sidebar.refreshFolderChatLists).not.toHaveBeenCalled();
	expect(api.requestRevisionReading).not.toHaveBeenCalled();
	render(WritingWorkspaceShell, {
		props: { loadWorkspace: vi.fn().mockRejectedValue(new Error('恢复失败')) },
		context
	});
	await screen.findByText(/恢复失败/);
	expect(screen.queryByTestId('workspace-editor')).toBeNull();
});

test('显式选择的对话优先于原活动对话', async () => {
	(page as unknown as Writable<{ url: URL }>).set({
		url: new URL('http://localhost/assignments/assignment-1/write?chat=selected-chat')
	});
	api.setWritingSessionActiveChat.mockResolvedValue({});
	api.getRevisionReadings.mockResolvedValue([{ purpose: 'first_read', status: 'ready' }]);
	render(WritingWorkspaceShell, {
		props: {
			loadWorkspace: vi.fn().mockResolvedValue({ ...workspace(true), active_chat_id: 'chat-1' })
		},
		context
	});
	await waitFor(() =>
		expect(screen.getByTestId('workspace-chat').getAttribute('data-initial-chat-id')).toBe(
			'selected-chat'
		)
	);
	expect(api.setWritingSessionActiveChat).toHaveBeenCalledTimes(1);
});

test('格式失败保留本地稿，停止自动重试；聊天输入不清空，手动重试成功后才发送', async () => {
	api.autosaveWritingSession.mockRejectedValue({
		status: 400,
		detail: 'Invalid paragraph alignment',
		requestId: 'request-safe',
		field: 'content_json.content.0.attrs.textAlign'
	});
	await openWriting();
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '尚未保存的修改' }
	});
	expect(createWritingBackup('student-1', 'session-1', 'draft').list()[0].data.document).toEqual(
		textDocument('尚未保存的修改')
	);
	await waitFor(() => expect(api.autosaveWritingSession).toHaveBeenCalledTimes(1), {
		timeout: 2500
	});
	await waitFor(() => expect(screen.getByText('错误编号', { exact: false })).toBeTruthy());
	expect(api.createWritingVersion).not.toHaveBeenCalled();
	await new Promise((resolve) => setTimeout(resolve, 2100));
	expect(api.autosaveWritingSession).toHaveBeenCalledTimes(1);
	await fireEvent.input(screen.getByLabelText('Test message'), {
		target: { value: '请看我的修改' }
	});
	await fireEvent.click(screen.getByText('Test send'));
	await waitFor(() =>
		expect(
			screen.getAllByText('消息尚未发送，输入已保留。请先处理稿件保存，再点击发送。').length
		).toBeGreaterThan(0)
	);
	expect((screen.getByLabelText('Test message') as HTMLInputElement).value).toBe('请看我的修改');
	expect(screen.queryByText('Test sent')).toBeNull();
	api.autosaveWritingSession.mockResolvedValue({ ok: true });
	await fireEvent.click(screen.getByRole('button', { name: '重试保存' }));
	await waitFor(() => expect(api.createProvenanceSegments).toHaveBeenCalledTimes(1));
	expect(createWritingBackup('student-1', 'session-1', 'draft').list()).toEqual([]);
	await fireEvent.click(screen.getByText('Test send'));
	await waitFor(() => expect(screen.getByText('Test sent')).toBeTruthy());
}, 10000);

test('重新打开时先显示服务器稿，确认恢复后才上传本地正文和原有来源记录', async () => {
	const page = await openWriting();
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '刷新前的修改' }
	});
	page.unmount();
	expect(api.autosaveWritingSession).not.toHaveBeenCalled();
	await openWriting();
	expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).value).toBe(
		JSON.stringify(draftJson)
	);
	expect(screen.getByText('发现本浏览器中尚未同步的稿件。')).toBeTruthy();
	expect(api.autosaveWritingSession).not.toHaveBeenCalled();
	await fireEvent.click(screen.getByRole('button', { name: '恢复此稿并保存' }));
	await waitFor(() => expect(api.autosaveWritingSession).toHaveBeenCalledTimes(1), {
		timeout: 2500
	});
	expect(api.autosaveWritingSession.mock.calls[0][2].content_json).toEqual(
		textDocument('刷新前的修改')
	);
	expect(api.createEditorOperations.mock.calls[0][2].operations[0].inserted_text).toBe(
		'刷新前的修改'
	);
});

test('保存旧快照期间继续输入，旧响应不能删除新输入的备份', async () => {
	const flight = deferred<unknown>();
	api.autosaveWritingSession.mockReturnValueOnce(flight.promise);
	await openWriting();
	await fireEvent.input(screen.getByTestId('workspace-editor'), { target: { value: '第一版' } });
	await waitFor(() => expect(api.autosaveWritingSession).toHaveBeenCalledTimes(1), {
		timeout: 2500
	});
	await fireEvent.input(screen.getByTestId('workspace-editor'), { target: { value: '第二版' } });
	flight.resolve({ ok: true });
	await waitFor(() => expect(api.createProvenanceSegments).toHaveBeenCalled());
	expect(createWritingBackup('student-1', 'session-1', 'draft').list()[0].data.document).toEqual(
		textDocument('第二版')
	);
});

test('部分保存失败后重试继续补来源记录，不跳过已创建版本的来源保存', async () => {
	api.createProvenanceSegments.mockRejectedValueOnce({ status: 400 });
	await openWriting();
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '来源需要保存' }
	});
	await waitFor(() => expect(screen.getByRole('button', { name: '重试保存' })).toBeTruthy(), {
		timeout: 2500
	});
	await fireEvent.click(screen.getByRole('button', { name: '重试保存' }));
	await waitFor(() => expect(api.createProvenanceSegments).toHaveBeenCalledTimes(2));
	expect(api.createWritingVersion).toHaveBeenCalledTimes(1);
	expect(api.createProvenanceSegments.mock.calls[1][2].version_id).toBe('version-1');
});

test('来源保存失败后继续改稿，重试使用各版本当时的来源而不混用新稿', async () => {
	api.createProvenanceSegments.mockRejectedValueOnce({ status: 400 });
	api.createWritingVersion
		.mockResolvedValueOnce({ id: 'first-version' })
		.mockResolvedValueOnce({ id: 'second-version' });
	await openWriting();
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '第一次修改' }
	});
	await waitFor(() => expect(screen.getByRole('button', { name: '重试保存' })).toBeTruthy(), {
		timeout: 2500
	});
	await fireEvent.input(screen.getByTestId('workspace-editor'), {
		target: { value: '第二次修改' }
	});
	await waitFor(() => expect(api.createProvenanceSegments).toHaveBeenCalledTimes(3), {
		timeout: 2500
	});
	expect(api.createProvenanceSegments.mock.calls[1][2]).toMatchObject({
		version_id: 'first-version'
	});
	expect(
		api.createProvenanceSegments.mock.calls[1][2].segments.map((s) => s.segment_text).join('')
	).toBe('第一次修改');
	expect(
		api.createProvenanceSegments.mock.calls[2][2].segments.map((s) => s.segment_text).join('')
	).toBe('第二次修改');
});

test('浏览器空间不足明确告警，仍尝试正常保存到服务器', async () => {
	await openWriting();
	const original = Storage.prototype.setItem;
	const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (key, value) {
		if (key.startsWith('writing-backup:')) throw new DOMException('Full', 'QuotaExceededError');
		return original.call(this, key, value);
	});
	try {
		await fireEvent.input(screen.getByTestId('workspace-editor'), {
			target: { value: '容量不足时也不能阻止远程保存' }
		});
		await waitFor(() =>
			expect(screen.getByText('本浏览器无法备份稿件，请立即复制全文或下载文字备份。')).toBeTruthy()
		);
		await waitFor(() => expect(api.createProvenanceSegments).toHaveBeenCalled(), { timeout: 2500 });
	} finally {
		spy.mockRestore();
	}
});

test('已批改作业的本地备份只能下载，不能通过恢复绕过只读限制', async () => {
	createWritingBackup<any>('student-1', 'session-1', 'draft').write({
		document: textDocument('本地未提交修改'),
		runs: [],
		operations: [],
		baseline: 1,
		pendingVersion: null
	});
	api.getRevisionReadings.mockResolvedValue([{ purpose: 'first_read', status: 'ready' }]);
	render(WritingWorkspaceShell, {
		props: {
			loadWorkspace: vi
				.fn()
				.mockResolvedValue({ ...workspace(true), review: { review_status: 'reviewed' } })
		},
		context
	});
	await waitFor(() =>
		expect(
			(screen.getByRole('button', { name: '恢复此稿并保存' }) as HTMLButtonElement).disabled
		).toBe(true)
	);
	expect((screen.getByRole('button', { name: '下载所选备份' }) as HTMLButtonElement).disabled).toBe(
		false
	);
	expect(api.autosaveWritingSession).not.toHaveBeenCalled();
});

test('离线积累超过千条编辑记录后分批同步，完整成功才移除备份', async () => {
	const text = '字'.repeat(1005);
	createWritingBackup<any>('student-1', 'session-1', 'draft').write({
		document: textDocument(text),
		baseline: 1,
		pendingVersion: null,
		runs: [{ startOffset: 0, endOffset: text.length, sourceType: 'user_typed' }],
		operations: Array.from({ length: 1005 }, (_, i) => ({
			op_type: 'keyboard_input',
			source_type: 'user_typed',
			start_offset: i,
			end_offset: i + 1,
			inserted_text: '字',
			batch_id: `test-${i}`,
			occurred_at_ms: 1794400000000 + i,
			client_sequence: i
		}))
	});
	await openWriting();
	await fireEvent.click(screen.getByRole('button', { name: '恢复此稿并保存' }));
	await waitFor(() => expect(api.createProvenanceSegments).toHaveBeenCalled(), { timeout: 2500 });
	expect(api.createEditorOperations.mock.calls.map((call) => call[2].operations.length)).toEqual([
		1000, 5
	]);
	expect(createWritingBackup('student-1', 'session-1', 'draft').list()).toEqual([]);
});

const runningReading = {
	id: 'reading-1',
	sequence_no: 1,
	purpose: 'first_read',
	status: 'running',
	created_at: 1000,
	context: {}
};

async function openStuckReading() {
	vi.useFakeTimers({ shouldAdvanceTime: true });
	api.getRevisionReadings.mockResolvedValue([runningReading]);
	const data = workspace(true);
	data.initial_state.readings = [runningReading];
	render(WritingWorkspaceShell, {
		props: { loadWorkspace: vi.fn().mockResolvedValue(data) },
		context
	});
	await screen.findByTestId('workspace-editor');
	await vi.advanceTimersByTimeAsync(READING_STALL_MS);
	return await screen.findByTestId('reading-lock-recovery');
}

test('刷新状态后看门狗重新计时：服务端状态没变也不会永久解除恢复条', async () => {
	await openStuckReading();
	await fireEvent.click(screen.getByText('刷新状态'));
	await waitFor(() => expect(screen.queryByTestId('reading-lock-recovery')).toBeNull());
	// 状态仍然是 running，响应式键不变；恢复动作必须显式重新武装看门狗。
	await vi.advanceTimersByTimeAsync(READING_STALL_MS);
	expect(await screen.findByTestId('reading-lock-recovery')).toBeTruthy();
});

test('重新读取带 force；服务端未重新认领时明确提示而不是静默无响应', async () => {
	await openStuckReading();
	api.requestRevisionReading.mockResolvedValue(runningReading);
	await fireEvent.click(screen.getByText('重新读取'));
	await waitFor(() =>
		expect(api.requestRevisionReading).toHaveBeenCalledWith(
			localStorage.token,
			'session-1',
			'first_read',
			undefined,
			{ force: true }
		)
	);
	await waitFor(() =>
		expect(toast.info).toHaveBeenCalledWith('服务端仍在处理上一次阅读，请稍候。')
	);
});

async function openRunningReading() {
	api.getRevisionReadings.mockResolvedValue([runningReading]);
	const data = workspace(true);
	data.initial_state.readings = [runningReading];
	render(WritingWorkspaceShell, {
		props: { loadWorkspace: vi.fn().mockResolvedValue(data) },
		context
	});
	const editor = (await screen.findByTestId('workspace-editor')) as HTMLTextAreaElement;
	await waitFor(() => expect(editor.readOnly).toBe(true));
	return editor;
}

test('取消等待后聊天侧新发起的一轮回复会恢复锁定（取消状态不粘滞）', async () => {
	const editor = await openRunningReading();
	const [cancel] = await screen.findAllByTestId('reading-cancel');
	expect(cancel.closest('[inert]')).toBeNull();
	await fireEvent.click(cancel);
	await waitFor(() => expect(editor.readOnly).toBe(false));
	// 聊天侧新的一轮回复开始：锁定必须恢复，不能因为上次取消过就永久失效。
	await fireEvent.click(screen.getByText('Test stream'));
	await waitFor(() =>
		expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).readOnly).toBe(true)
	);
});

test('仅由聊天流式引起的锁定不显示「取消等待」', async () => {
	await openWriting();
	const editor = screen.getByTestId('workspace-editor') as HTMLTextAreaElement;
	expect(editor.readOnly).toBe(false);
	await fireEvent.click(screen.getByText('Test stream'));
	await waitFor(() => expect(editor.readOnly).toBe(true));
	// 聊天区已有真正的「停止生成」，这里只隐藏遮罩的取消会误导学生以为生成已中止。
	expect(screen.queryByTestId('reading-cancel')).toBeNull();
	await fireEvent.click(screen.getByText('Test stream'));
	await waitFor(() => expect(editor.readOnly).toBe(false));
});

test('取消等待后重新加载工作区仍按服务端状态恢复锁定', async () => {
	const editor = await openRunningReading();
	const [cancel] = await screen.findAllByTestId('reading-cancel');
	await fireEvent.click(cancel);
	await waitFor(() => expect(editor.readOnly).toBe(false));
	api.autosaveWritingSession.mockRejectedValueOnce({
		status: 409,
		code: 'draft_revision_conflict'
	});
	await fireEvent.input(editor, { target: { value: '取消后继续改写的正文' } });
	const reload = await screen.findByRole('button', { name: '重新加载最新稿件' }, { timeout: 5000 });
	await fireEvent.click(reload);
	await waitFor(() =>
		expect((screen.getByTestId('workspace-editor') as HTMLTextAreaElement).readOnly).toBe(true)
	);
});

test('被 force 接管后旧请求的返回不覆盖 readings，也不误清忙碌状态', async () => {
	await openStuckReading();
	const first = deferred<any>();
	const second = deferred<any>();
	const ready = { ...runningReading, status: 'ready' };
	api.requestRevisionReading.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
	await fireEvent.click(screen.getByText('重新读取'));
	await waitFor(() => expect(api.requestRevisionReading).toHaveBeenCalledTimes(1));
	await vi.advanceTimersByTimeAsync(READING_STALL_MS);
	await screen.findByTestId('reading-lock-recovery');
	await fireEvent.click(screen.getByText('重新读取'));
	await waitFor(() => expect(api.requestRevisionReading).toHaveBeenCalledTimes(2));
	first.resolve(runningReading);
	await tick();
	// 旧请求过期：既不能把界面标成不忙，也不能覆盖新请求的结果。
	expect(screen.getByTestId('workspace-chat').getAttribute('aria-busy')).toBe('true');
	api.getRevisionReadings.mockResolvedValue([ready]);
	second.resolve(ready);
	await waitFor(() =>
		expect(screen.getByTestId('workspace-chat').getAttribute('aria-busy')).toBe('false')
	);
});
