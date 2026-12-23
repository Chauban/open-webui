// @vitest-environment jsdom
import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { writingExtensions } from './writing-document-extensions';
import { textDocument } from '$lib/utils/writing-document';

const api = vi.hoisted(() => ({ getWritingMaterialAsset: vi.fn(), readWritingImage: vi.fn() }));
vi.mock('$lib/apis/education', async (original) => ({
	...(await original<typeof import('$lib/apis/education')>()),
	...api
}));

const t = (key: string, options?: Record<string, unknown>) =>
	options ? key.replace(/{{(\w+)}}/g, (_match, name) => String(options[name])) : key;

const figure = (blockId: string, caption?: string) => ({
	type: 'writingImage',
	attrs: { materialId: 'file', blockId, width: 100 },
	...(caption ? { content: [{ type: 'text', text: caption }] } : {})
});

let editor: Editor;
let element: HTMLElement;

const mount = (content: unknown[]) => {
	element = globalThis.document.createElement('div');
	globalThis.document.body.append(element);
	editor = new Editor({
		element,
		extensions: [
			StarterKit,
			...writingExtensions({ t, sessionId: () => 'session', imageReading: () => false })
		],
		content: { type: 'doc', content }
	});
};

const labelled = () =>
	[...element.querySelectorAll('figure')].map((node) => [
		node.querySelector('figcaption')?.textContent,
		node.querySelector('[data-testid="writing-figure-number"]')?.textContent
	]);

const numbers = () =>
	[...element.querySelectorAll<HTMLElement>('[data-testid="writing-figure-number"]')].map((node) =>
		node.hidden ? '' : node.textContent
	);

beforeEach(() => {
	api.getWritingMaterialAsset.mockResolvedValue(new Blob(['image']));
	URL.createObjectURL = vi.fn(() => 'blob:preview');
	URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
	editor?.destroy();
	element?.remove();
	vi.clearAllMocks();
});

test('图注自动按正文顺序编号', () => {
	mount([figure('m1', '实验装置'), figure('m2', '对照组'), figure('m3', '结果')]);
	expect(numbers()).toEqual(['图 1', '图 2', '图 3']);
});

test('学生已手写图号时不重复叠加前缀', () => {
	mount([figure('m1', '图 1 实验装置'), figure('m2', 'Figure 2 setup'), figure('m3', '第三张')]);
	expect(numbers()).toEqual(['', '', '图 3']);
	expect(element.querySelectorAll('figcaption')[0].textContent).toBe('图 1 实验装置');
});

test('没有图注的图也显示编号，正文交叉引用才对得上', () => {
	mount([figure('m1'), figure('m2', '对照组')]);
	expect(numbers()).toEqual(['图 1', '图 2']);
});

test('自动前缀写在图注内容之外，不篡改学生文字', () => {
	mount([figure('m1', '实验装置')]);
	const prefix = element.querySelector('[data-testid="writing-figure-number"]')!;
	expect(prefix.closest('figcaption')).toBeNull();
	expect(prefix.getAttribute('contenteditable')).toBe('false');
	expect(element.querySelector('figcaption')?.textContent).toBe('实验装置');
	expect(editor.getJSON().content?.[0].content?.[0]).toMatchObject({ text: '实验装置' });
});

test('图号跟随正文顺序实时更新', async () => {
	mount([textDocument('前文').content![0], figure('m1', '甲'), figure('m2', '乙')]);
	expect(numbers()).toEqual(['图 1', '图 2']);
	const move = [...element.querySelectorAll('button')].find((b) => b.textContent === '下移')!;
	move.dispatchEvent(new globalThis.MouseEvent('click', { bubbles: true }));
	await new Promise((resolve) => setTimeout(resolve, 0));
	// 图注跟着自己的图走，编号按新的正文顺序重算。
	expect(labelled()).toEqual([
		['乙', '图 1'],
		['甲', '图 2']
	]);
});
