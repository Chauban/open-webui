import DOMPurify from 'dompurify';
import { Marked } from 'marked';
import { prepareWritingPaste } from './writing-paste';

/**
 * 独立的 marked 实例：聊天渲染往全局 marked 上挂了公式、引用、脚注等扩展，
 * 粘贴转换不能跟着变，否则同一段 Markdown 在编辑器里和聊天里会变成两样东西。
 */
// breaks: true —— 段落里的单个换行必须保留成硬换行（<br>）。
// 默认的 breaks: false 会把「第一段文字\n第二段文字」折叠成一个 ASCII 空格，
// 混合文本（普通多行 + 列表）粘贴后学生原来的分行就丢了。
const parser = new Marked({ gfm: true, breaks: true });

/** 逐行的块级结构判据。普通中文段落一条都碰不上，粘贴进来仍然是纯文本。 */
const BLOCK_MARKERS = [
	/^ {0,3}#{1,6}[ \t]+\S/, // ATX 标题
	/^ {0,3}>[ \t]*\S/, // 引用
	/^ {0,3}(?:[-*+]|\d{1,9}[.)])[ \t]+\S/, // 无序／有序列表
	/^ {0,3}(?:`{3,}|~{3,})/ // 围栏代码
];
const PIPE_ROW = /^ {0,3}\|.*\|.*$/;
const HTML_TAG = /<[a-zA-Z][^>\n]*>/;

/**
 * 保守判断：只有出现明确的块级 Markdown 结构才认为这是一次 Markdown 粘贴。
 * 单纯的 **加粗**、反引号这类行内写法不足以触发，避免把普通段落改写成富文本。
 */
export function looksLikeWritingMarkdown(text: string): boolean {
	if (!text || !text.trim() || HTML_TAG.test(text)) return false;
	const lines = text.split(/\r\n?|\n/);
	return lines.some(
		(line, index) =>
			BLOCK_MARKERS.some((marker) => marker.test(line)) ||
			(PIPE_ROW.test(line) && PIPE_ROW.test(lines[index + 1] ?? ''))
	);
}

/** 把 Markdown 粘贴转成可以直接交给 ProseMirror 解析的 HTML；不像 Markdown 时返回 null。 */
export function writingMarkdownHtml(text: string): string | null {
	if (!looksLikeWritingMarkdown(text)) return null;
	const rendered = parser.parse(text);
	if (typeof rendered !== 'string' || !rendered.trim()) return null;
	const parsed = new DOMParser().parseFromString(DOMPurify.sanitize(rendered), 'text/html');
	// 图片必须走稿件导入管线；粘贴里的 Markdown 图片只留下替代文字，不留外链图。
	for (const image of parsed.querySelectorAll('img')) {
		image.replaceWith(parsed.createTextNode(image.getAttribute('alt') ?? ''));
	}
	const { html } = prepareWritingPaste(parsed.body.innerHTML);
	return html.trim() ? html : null;
}
