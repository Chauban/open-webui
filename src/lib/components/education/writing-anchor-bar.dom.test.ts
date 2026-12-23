// @vitest-environment jsdom
import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { cleanup, render } from '@testing-library/svelte';
import { fireEvent } from '@testing-library/dom';
import { readable } from 'svelte/store';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import WritingAnchorBar from './WritingAnchorBar.svelte';
import { writingExtensions } from './writing-document-extensions';

const api = vi.hoisted(() => ({
	getWritingMaterialAsset: vi.fn(),
	readWritingImage: vi.fn(),
	getChatById: vi.fn()
}));
vi.mock('$lib/apis/education', async (original) => ({
	...(await original<typeof import('$lib/apis/education')>()),
	getWritingMaterialAsset: api.getWritingMaterialAsset,
	readWritingImage: api.readWritingImage
}));
vi.mock('$lib/apis/chats', () => ({ getChatById: api.getChatById }));

const context = new Map([['i18n', readable({ t: (key: string) => key })]]);

const reading = {
	id: 'r1',
	sequence_no: 1,
	purpose: 'first_read',
	source_text: '理由和证据之间仍有需要解释的联系。',
	source_version_id: null,
	source_hash: 'hash',
	status: 'ready',
	created_at: 1,
	completed_at: 2,
	model_id: 'model',
	thinking: null,
	context: {},
	feedback: {
		understanding: '',
		strength: null,
		focus: [
			{ quote: '理由和证据之间', feedback: '请解释这一句。' },
			{ quote: '这句已经被改掉了', feedback: '正文里已经找不到。' }
		],
		overview: ''
	}
} as any;

let editor: Editor;
let element: HTMLElement;

beforeEach(() => {
	element = globalThis.document.createElement('div');
	globalThis.document.body.append(element);
	editor = new Editor({
		element,
		extensions: [
			StarterKit,
			...writingExtensions({
				t: (key) => key,
				sessionId: () => 'session',
				imageReading: () => false
			})
		],
		content: {
			type: 'doc',
			content: [
				{
					type: 'paragraph',
					content: [{ type: 'text', text: '理由和证据之间仍有需要解释的联系。' }]
				}
			]
		}
	});
});

afterEach(() => {
	cleanup();
	editor.destroy();
	element.remove();
	vi.clearAllMocks();
});

const button = (container: HTMLElement, label: string) =>
	[...container.querySelectorAll('button')].find((item) => item.textContent === label)!;

test('点击定位原文会在正文里高亮对应原句且不改文档', async () => {
	const before = JSON.stringify(editor.getJSON());
	const rendered = render(WritingAnchorBar, {
		props: { editor, readings: [reading], chatId: '' },
		context
	});
	await fireEvent.click(button(rendered.container, '展开'));
	await fireEvent.click(button(rendered.container, '定位原文'));
	expect(element.querySelector('.writing-anchor-highlight')?.textContent).toBe('理由和证据之间');
	expect(JSON.stringify(editor.getJSON())).toBe(before);
});

test('原句已被学生改写时给出提示与阅读时的对照', async () => {
	const rendered = render(WritingAnchorBar, {
		props: { editor, readings: [{ ...reading, source_text: '这句已经被改掉了。' }], chatId: '' },
		context
	});
	await fireEvent.click(button(rendered.container, '展开'));
	const locate = [...rendered.container.querySelectorAll('button')].filter(
		(item) => item.textContent === '定位原文'
	)[1];
	await fireEvent.click(locate);
	expect(element.querySelector('.writing-anchor-highlight')).toBeNull();
	expect(rendered.container.textContent).toContain('该原句可能已被你修改。');
	expect(rendered.container.textContent).toContain('这句已经被改掉了');
});

test('对话回复里引用的原句同样可以定位', async () => {
	api.getChatById.mockResolvedValue({
		chat: {
			history: {
				messages: {
					a1: { role: 'assistant', content: '你在「仍有需要解释的联系」这里可以补一句。' }
				}
			}
		}
	});
	const rendered = render(WritingAnchorBar, {
		props: { editor, readings: [], chatId: 'chat-1' },
		context
	});
	await vi.waitFor(() => expect(rendered.container.querySelector('section')).not.toBeNull());
	await fireEvent.click(button(rendered.container, '展开'));
	expect(rendered.container.textContent).toContain('仍有需要解释的联系');
	await fireEvent.click(button(rendered.container, '定位原文'));
	expect(element.querySelector('.writing-anchor-highlight')?.textContent).toBe(
		'仍有需要解释的联系'
	);
});
