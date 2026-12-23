import { expect, test } from 'vitest';
import { marked } from 'marked';
import markedKatexExtension from '$lib/utils/marked/katex-extension';
import { normalizeDisplayMath } from './markdown-display-math';

marked.use(markedKatexExtension({ throwOnError: false }));

const tokens = (src: string) => marked.lexer(src);
const isBlock = (src: string) => tokens(src).some((token) => token.type === 'blockKatex');
const mathText = (src: string) =>
	(tokens(src).find((token) => token.type === 'blockKatex') as { text?: string } | undefined)?.text;

test('独立公式行尾的空白让它退回行内，去掉后恢复块级渲染', () => {
	for (const src of ['$$E = mc^2$$ ', '$$E = mc^2$$\t', '文字\n$$E = mc^2$$  ']) {
		expect(isBlock(src)).toBe(false);
		expect(normalizeDisplayMath(src)).not.toBe(src);
		expect(isBlock(normalizeDisplayMath(src))).toBe(true);
	}
});

test('公式体一个字符都不改', () => {
	expect(mathText(normalizeDisplayMath('$$E = mc^2$$ '))).toBe('E = mc^2');
	const multiline = mathText(normalizeDisplayMath('$$\na = b\nc = d\n$$ '))!;
	expect(multiline).toContain('a = b');
	expect(multiline).toContain('c = d');
});

test('围栏代码块、行内代码、缩进代码块和句内公式都不动', () => {
	for (const text of [
		'```md\n$$E = mc^2$$ \n```',
		'~~~\n$$E = mc^2$$ \n~~~',
		'行内代码 `$$x$$ ` 不动',
		'    $$E = mc^2$$ ',
		'\t$$E = mc^2$$ ',
		'由 $$E = mc^2$$ 可知',
		'$$E = mc^2$$。',
		'$$a$$ 和 $$b$$',
		'$$\na = b\n$$'
	])
		expect(normalizeDisplayMath(text)).toBe(text);
});

test('CRLF 行尾保留，只去掉公式后的空白', () => {
	expect(normalizeDisplayMath('$$E = mc^2$$ \r\n文字')).toBe('$$E = mc^2$$\r\n文字');
});

test('重复处理结果稳定', () => {
	const text = '因此\n$$E = mc^2$$ \n所以';
	expect(normalizeDisplayMath(normalizeDisplayMath(text))).toBe(normalizeDisplayMath(text));
});

test('上下没有空行的独占行公式仍是块级（katex-extension 原生支持，预处理不改动）', () => {
	for (const src of [
		'正文\n$$x^2$$\n正文',
		'正文\n$$\nx^2\n$$\n正文',
		'正文\n$$x^2$$',
		'$$x^2$$\n正文'
	]) {
		expect(normalizeDisplayMath(src)).toBe(src);
		expect(isBlock(src)).toBe(true);
		expect(isBlock(normalizeDisplayMath(src))).toBe(true);
	}
});

test('中文输入法的全角空格与 NBSP 结尾公式同样恢复块级', () => {
	for (const src of [
		'正文\n$$x^2$$\u3000\n正文',
		'正文\n$$x^2$$\u00a0\n正文',
		'$$x^2$$\u3000',
		'$$x^2$$\u00a0',
		'$$x^2$$ \u3000\u00a0\t'
	]) {
		expect(normalizeDisplayMath(src)).not.toBe(src);
		expect(isBlock(normalizeDisplayMath(src))).toBe(true);
	}
	// 行尾空白后还有换行时，katex-extension 的 isBlockBoundary 自身就放行（未走预处理的渲染入口也不退回行内）。
	for (const src of ['正文\n$$x^2$$\u3000\n正文', '正文\n$$x^2$$\u00a0\n正文'])
		expect(isBlock(src)).toBe(true);
	expect(normalizeDisplayMath('$$x^2$$\u3000')).toBe('$$x^2$$');
	expect(normalizeDisplayMath('$$x^2$$\u00a0\r\n文字')).toBe('$$x^2$$\r\n文字');
});

test('公式行前置全角空格不影响块级识别', () => {
	const src = '正文\n\u3000\u3000$$x^2$$\n正文';
	expect(normalizeDisplayMath(src)).toBe(src);
	expect(isBlock(src)).toBe(true);
});

test('全角空格与 NBSP 只在公式行尾被清除，句内与代码里不动', () => {
	for (const text of [
		'由 $$E = mc^2$$\u3000可知',
		'$$E = mc^2$$\u3000。',
		'```md\n$$E = mc^2$$\u3000\n```',
		'行内代码 `$$x$$\u3000` 不动'
	])
		expect(normalizeDisplayMath(text)).toBe(text);
});
