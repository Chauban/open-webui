// @vitest-environment jsdom
import { fireEvent, waitFor } from '@testing-library/dom';
import { cleanup, render } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';
import WritingPaste from './test-fixtures/WritingPaste.svelte';

const api = vi.hoisted(() => ({ getWritingMaterialAsset: vi.fn(), readWritingImage: vi.fn() }));
vi.mock('$lib/apis/education', async (original) => ({
	...(await original<typeof import('$lib/apis/education')>()),
	...api
}));

afterEach(cleanup);

/** 只有 text/plain 的剪贴板粘贴：Typora 源码模式、纯 .md 文本走的就是这条路径。 */
const pastePlain = async (text: string, html = '') => {
	const rendered = render(WritingPaste, {
		props: { onImportFiles: vi.fn(), onProsePaste: vi.fn() },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	await waitFor(() =>
		expect(rendered.container.querySelector('.tiptap')?.textContent).toBe('已有正文')
	);
	await fireEvent.paste(rendered.container.querySelector('.tiptap')!, {
		clipboardData: {
			files: [],
			items: [],
			// 其它类型（如 vscode-editor-data）一律为空，避免被别的插件当成 JSON 解析。
			getData: (type: string) => (type === 'text/plain' ? text : type === 'text/html' ? html : '')
		}
	});
	return rendered.container.querySelector('.tiptap')!;
};

test('Typora 复制的 Markdown 纯文本粘贴成标题、列表和引用', async () => {
	const editor = await pastePlain(
		['## 实验结果', '', '- 第一点', '- 第二点', '', '> 结论'].join('\n')
	);
	expect(editor.querySelector('h2')?.textContent).toBe('实验结果');
	expect(editor.querySelectorAll('ul li')).toHaveLength(2);
	expect(editor.querySelector('blockquote')?.textContent).toContain('结论');
});

test('普通中文段落保持纯文本，不被改成列表或斜体', async () => {
	const editor = await pastePlain('这是一段普通正文，中间有 - 短横线 和 * 星号，不应该被改写。');
	expect(editor.querySelector('ul')).toBeNull();
	expect(editor.querySelector('em')).toBeNull();
	expect(editor.textContent).toContain('这是一段普通正文');
});

test('剪贴板带 HTML 时按 HTML 粘贴，不走 Markdown 转换', async () => {
	const editor = await pastePlain('# 标题', '<p>富文本段落</p>');
	expect(editor.querySelector('h1')).toBeNull();
	expect(editor.textContent).toContain('富文本段落');
});

test('混合文本粘贴后普通换行仍然是分行，不被折叠成一个空格', async () => {
	const editor = await pastePlain('第一段文字\n第二段文字\n- 列表项');
	expect(editor.querySelector('p')?.innerHTML).toContain('第一段文字<br>第二段文字');
	expect(editor.querySelector('ul li')?.textContent).toContain('列表项');
});

test('Markdown 图片不直接进稿件，只留下替代文字', async () => {
	const editor = await pastePlain('- ![实验装置](https://example.org/a.png)');
	expect(editor.querySelector('img')).toBeNull();
	expect(editor.textContent).toContain('实验装置');
});
