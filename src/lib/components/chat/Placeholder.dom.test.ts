// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';

vi.mock('$lib/stores', () => ({
	config: readable({}),
	user: readable({ id: 'student' }),
	models: readable([{ id: 'm1', name: 'M1' }]),
	temporaryChatEnabled: readable(false),
	selectedFolder: readable(null)
}));
vi.mock('$lib/stores/chatList', () => ({
	refreshChatList: vi.fn(),
	refreshFolderChatLists: vi.fn()
}));
vi.mock('$lib/apis/folders', () => ({ updateFolderById: vi.fn() }));
vi.mock('./MessageInput.svelte', () => import('./test-fixtures/ComposerInput.svelte'));
vi.mock('./Suggestions.svelte', () => import('../education/test-fixtures/WorkspaceEmpty.svelte'));
vi.mock(
	'./Placeholder/FolderPlaceholder.svelte',
	() => import('../education/test-fixtures/WorkspaceEmpty.svelte')
);
vi.mock(
	'./Placeholder/FolderTitle.svelte',
	() => import('../education/test-fixtures/WorkspaceEmpty.svelte')
);

import Placeholder from './Placeholder.svelte';

afterEach(cleanup);

const context = new Map([['i18n', readable({ t: (key: string) => key })]]);
const props = {
	selectedModels: [''],
	history: { messages: {}, currentId: null },
	createMessagePair: vi.fn(),
	stopResponse: vi.fn()
};
const guidance = [
	'在右侧写正文：初稿和修改都写在右边的写作区。',
	'在左侧与 AI 讨论：把想改的地方告诉 AI，它会给出建议。',
	'完成后提交：保存无误后，点击「提交作业」。'
];

test('写作区空态给出右侧写正文、左侧讨论、完成后提交三条引导', () => {
	render(Placeholder, { props: { ...props, writingWorkspace: true }, context });
	for (const line of guidance) expect(screen.getByText(line)).toBeTruthy();
});

test('普通对话空态不显示写作区引导', () => {
	render(Placeholder, { props: { ...props, writingWorkspace: false }, context });
	for (const line of guidance) expect(screen.queryByText(line)).toBeNull();
});
