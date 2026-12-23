// @vitest-environment jsdom
import { expect, test } from 'vitest';
import { looksLikeWritingMarkdown, writingMarkdownHtml } from './writing-markdown';

const typora = [
	'# 实验报告',
	'',
	'正文段落，包含 **加粗** 与 `代码`。',
	'',
	'- 第一点',
	'- 第二点',
	'',
	'> 引用一句',
	'',
	'1. 步骤一',
	'2. 步骤二',
	'',
	'```js',
	'const a = 1;',
	'```'
].join('\n');

test('Typora 复制出来的 Markdown 整段转成结构化富文本', () => {
	expect(looksLikeWritingMarkdown(typora)).toBe(true);
	const html = writingMarkdownHtml(typora)!;
	expect(html).toContain('<h1>实验报告</h1>');
	expect(html).toContain('<strong>加粗</strong>');
	expect(html).toContain('<code>代码</code>');
	expect(html).toContain('<ul>');
	expect(html).toContain('<blockquote>');
	expect(html).toContain('<ol>');
	expect(html).toContain('<pre>');
	expect(html).toContain('const a = 1;');
});

test('普通中文段落和只有行内写法的文字不转换', () => {
	for (const text of [
		'这是一段普通的中文正文，学生从别处复制过来，不应该被改写。',
		'第一点\n第二点\n第三点',
		'这里只有 **一处加粗**，其余都是正文。',
		'变量 `x` 和 `y` 是两个符号。',
		'参见 https://example.org/paper 这篇文献。',
		''
	]) {
		expect(looksLikeWritingMarkdown(text)).toBe(false);
		expect(writingMarkdownHtml(text)).toBeNull();
	}
});

test('含 HTML 标签的纯文本保持原样，不替学生解释标签', () => {
	const text = '# 标题\n<p>已经是一段 HTML</p>';
	expect(looksLikeWritingMarkdown(text)).toBe(false);
	expect(writingMarkdownHtml(text)).toBeNull();
});

test('Markdown 图片只保留替代文字，外链图片不进稿件', () => {
	const html = writingMarkdownHtml('- ![实验装置图](https://example.org/a.png)')!;
	expect(html).not.toContain('<img');
	expect(html).toContain('实验装置图');
});

test('不安全的链接地址被去掉，文字保留', () => {
	const html = writingMarkdownHtml('- [点开](javascript:alert(1))')!;
	expect(html).not.toContain('javascript:');
	expect(html).toContain('点开');
});

test('混合文本里的普通换行保留成分行，不被折叠成一个空格', () => {
	const html = writingMarkdownHtml('第一段文字\n第二段文字\n- 列表项\n第三段文字\n第四段文字')!;
	expect(html).toContain('第一段文字<br>第二段文字');
	// 列表项里的续行同样不能被折叠。
	expect(html).toContain('列表项<br>第三段文字<br>第四段文字');
	expect(html).not.toContain('第一段文字 第二段文字');
});

test('保留换行的同时不放松净化：危险链接与脚本仍被去掉', () => {
	const html = writingMarkdownHtml(
		'- [点开](javascript:alert(1))\n第二行\n- [正常](https://example.org/paper)'
	)!;
	expect(html).not.toContain('javascript:');
	expect(html).toContain('点开');
	expect(html).toContain('https://example.org/paper');
	expect(html).toContain('<br>');
});

test('表格需要连续两行管道才触发，单行管道文字不动', () => {
	expect(looksLikeWritingMarkdown('| 要素 | 表现 |\n| 观点 | 明确 |')).toBe(true);
	expect(looksLikeWritingMarkdown('| 只是正文里的一行 |')).toBe(false);
});
