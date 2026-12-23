// @vitest-environment jsdom
import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { fireEvent, waitFor } from '@testing-library/dom';
import {
	clearAnchorHighlight,
	convertMarkdownFormulas,
	highlightQuote,
	renderFormulaHtml,
	writingExtensions
} from './writing-document-extensions';
import { documentText } from '$lib/utils/writing-document';
import {
	applySourceMapChange,
	sourceRunsToProvenanceSegments
} from '$lib/utils/writing-source-map';

const api = vi.hoisted(() => ({ getWritingMaterialAsset: vi.fn(), readWritingImage: vi.fn() }));
vi.mock('$lib/apis/education', async (original) => ({
	...(await original<typeof import('$lib/apis/education')>()),
	...api
}));

let editor: Editor;
let element: HTMLElement;

const content = () => ({
	type: 'doc',
	content: [
		{
			type: 'paragraph',
			content: [
				{ type: 'text', text: '能量关系' },
				{ type: 'mathInline', attrs: { latex: 'E=mc^2' } }
			]
		},
		{ type: 'mathBlock', attrs: { latex: '\\frac{a}{b}' } },
		{ type: 'paragraph', content: [{ type: 'text', text: '结尾段落' }] }
	]
});

beforeEach(() => {
	const dialog = globalThis.HTMLDialogElement.prototype as any;
	if (!dialog.showModal) {
		dialog.showModal = function () {
			this.setAttribute('open', '');
		};
	}
	if (!dialog.close) {
		dialog.close = function () {
			this.removeAttribute('open');
			this.dispatchEvent(new globalThis.Event('close'));
		};
	}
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
		content: content()
	});
});

afterEach(() => {
	editor.destroy();
	element.remove();
	globalThis.document.querySelectorAll('dialog').forEach((dialog) => dialog.remove());
	vi.clearAllMocks();
});

test('公式节点渲染 KaTeX 并保留 LaTeX 源码', async () => {
	await waitFor(() => expect(element.querySelectorAll('.katex').length).toBe(2));
	expect(editor.getJSON().content?.[0].content?.[1]).toMatchObject({
		type: 'mathInline',
		attrs: { latex: 'E=mc^2' }
	});
	expect(documentText(editor.getJSON() as any)).toBe(
		'能量关系$E=mc^2$\n$$\\frac{a}{b}$$\n结尾段落'
	);
});

test('公式文本投影与后端 document_text 逐字一致', () => {
	expect(editor.getText({ blockSeparator: '\n' })).toBe(
		'能量关系$E=mc^2$\n$$\\frac{a}{b}$$\n结尾段落'
	);
	expect(editor.getText({ blockSeparator: '\n' })).toBe(documentText(editor.getJSON() as any));
});

test('含公式的稿件编辑后来源映射仍与服务端文本逐字对齐', () => {
	const before = documentText(editor.getJSON() as any);
	const runs = applySourceMapChange({
		previousText: '',
		nextText: before,
		runs: [],
		source: { sourceType: 'ai_inserted', sourceMessageId: 'm1' }
	});

	// 学生在公式之后继续打字：客户端与服务端必须拿到同一份文本。
	editor.commands.setTextSelection(editor.state.doc.content.size - 1);
	editor.commands.insertContent('新增一句');
	const after = documentText(editor.getJSON() as any);
	expect(editor.getText({ blockSeparator: '\n' })).toBe(after);
	expect(after).toContain('$$\\frac{a}{b}$$');

	const nextRuns = applySourceMapChange({
		previousText: before,
		nextText: after,
		runs,
		source: { sourceType: 'user_typed' }
	});
	const segments = sourceRunsToProvenanceSegments(after, nextRuns);
	// 服务端 build_source_map_highlights 的判定：final_text[start:end] 必须逐字等于 segment_text。
	for (const segment of segments) {
		expect(after.slice(segment.start_offset, segment.end_offset)).toBe(segment.segment_text);
	}
	// 公式之后的来源片段不能丢。
	expect(segments.some((segment) => segment.segment_text.includes('结尾段落'))).toBe(true);
});

test('恶意 LaTeX 不会变成可执行链接或脚本', () => {
	const html = renderFormulaHtml('\\href{javascript:alert(1)}{x}', false);
	expect(html).not.toMatch(/<a\b/i);
	expect(html).not.toMatch(/href=/i);
	expect(html).not.toMatch(/onclick=/i);
	const parsed = new globalThis.DOMParser().parseFromString(html, 'text/html');
	expect(parsed.querySelector('[href], [onclick], script')).toBeNull();
	expect(html.toLowerCase()).not.toContain('<script');

	const block = renderFormulaHtml('\\htmlData{onclick=alert(1)}{x}', true);
	const blockDocument = new globalThis.DOMParser().parseFromString(block, 'text/html');
	expect(blockDocument.querySelector('[onclick], [href], script')).toBeNull();
});

test('点击公式可以改 LaTeX 源码', async () => {
	await waitFor(() => expect(element.querySelector('.writing-math-inline')).not.toBeNull());
	await fireEvent.click(element.querySelector('.writing-math-inline')!);
	const dialog = globalThis.document.querySelector('dialog')!;
	const textarea = dialog.querySelector('textarea')!;
	expect(textarea.value).toBe('E=mc^2');
	await fireEvent.input(textarea, { target: { value: 'E=mc^3' } });
	const save = [...dialog.querySelectorAll('button')].find(
		(button) => button.textContent === 'Save'
	)!;
	await fireEvent.click(save);
	expect((editor.getJSON() as any).content?.[0].content?.[1]?.attrs?.latex).toBe('E=mc^3');
});

test('锚点高亮只改视图，不改文档也不触发更新', () => {
	const before = JSON.stringify(editor.getJSON());
	const updates: unknown[] = [];
	editor.on('update', (event) => updates.push(event));
	expect(highlightQuote(editor, '能量关系')).toBe(true);
	expect(element.querySelector('.writing-anchor-highlight')?.textContent).toBe('能量关系');
	expect(JSON.stringify(editor.getJSON())).toBe(before);
	expect(updates).toHaveLength(0);
	clearAnchorHighlight(editor);
	expect(element.querySelector('.writing-anchor-highlight')).toBeNull();
});

test('原句已被改写时不高亮', () => {
	expect(highlightQuote(editor, '完全不存在的原句内容')).toBe(false);
	expect(element.querySelector('.writing-anchor-highlight')).toBeNull();
});

test('Markdown 粘贴里的公式转成公式节点', () => {
	const body = new globalThis.DOMParser().parseFromString(
		'<p>能量 $E=mc^2$ 关系</p><p>$$a^2+b^2$$</p>',
		'text/html'
	).body;
	convertMarkdownFormulas(body);
	expect(body.querySelector('[data-math-inline]')?.getAttribute('data-latex')).toBe('E=mc^2');
	expect(body.querySelector('[data-math-block]')?.getAttribute('data-latex')).toBe('a^2+b^2');
});

test('两个金额不会被误判成公式', () => {
	const body = new globalThis.DOMParser().parseFromString(
		'<p>价格 $5 和 $10</p><p>costs $3 to $8</p>',
		'text/html'
	).body;
	convertMarkdownFormulas(body);
	expect(body.querySelector('[data-math-inline]')).toBeNull();
	expect(body.querySelector('[data-math-block]')).toBeNull();
	expect(body.textContent).toContain('价格 $5 和 $10');
	expect(body.textContent).toContain('costs $3 to $8');
});

test('单字符与带空格的行内公式仍然转换', () => {
	const body = new globalThis.DOMParser().parseFromString(
		'<p>变量 $x$ 与 $E = mc^2$ 关系</p>',
		'text/html'
	).body;
	convertMarkdownFormulas(body);
	expect(
		[...body.querySelectorAll('[data-math-inline]')].map((node) => node.getAttribute('data-latex'))
	).toEqual(['x', 'E = mc^2']);
});
