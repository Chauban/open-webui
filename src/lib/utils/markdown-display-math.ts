const FENCE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
const INDENTED_CODE = /^(?: {4,}|\t)/;

/** 这一行里最后一个不在行内代码里的 $$；找不到返回 -1。 */
const lastMathDelimiter = (line: string): number => {
	let index = 0;
	let found = -1;
	while (index < line.length) {
		const char = line[index];
		if (char === '\\') {
			index += 2;
			continue;
		}
		if (char === '`') {
			const run = /^`+/.exec(line.slice(index))![0];
			const end = line.indexOf(run, index + run.length);
			// 行内代码没有闭合：后面的内容不再判断，保留已经找到的位置。
			if (end === -1) return found;
			index = end + run.length;
			continue;
		}
		if (char === '$' && line[index + 1] === '$') {
			found = index;
			index += 2;
			continue;
		}
		index += 1;
	}
	return found;
};

/**
 * 聊天侧的 KaTeX 块规则要求收尾的 $$ 后面紧跟换行或文本结尾。
 * 模型输出或复制粘贴常在独立公式的行尾留下空白（半角空格、制表符，中文输入法下的全角空格与 NBSP），
 * 公式就退回行内渲染，缩在句子里。
 * 这里只去掉「行尾 $$ 之后的空白」，公式体一个字都不改；
 * 围栏代码块、缩进代码块和行内代码里的 $$ 保持原样。
 * 行尾紧跟标点（如 `$$E=mc^2$$。`）或整行被 Tab／四个空格缩进时按 Markdown 语义本就不是独立公式，不做改写。
 * 注意：上下没有空行的独占行 $$ 块级公式由 katex-extension 原生支持，本预处理不改动这类输入。
 * 只改显示用的字符串，不回写数据库里的消息原文。
 */
export function normalizeDisplayMath(content: string): string {
	const lines = content.split('\n');
	const result: string[] = [];
	let fence: { char: string; length: number } | null = null;
	for (const line of lines) {
		const marker = FENCE.exec(line);
		if (marker) {
			if (!fence) fence = { char: marker[1][0], length: marker[1].length };
			else if (marker[1][0] === fence.char && marker[1].length >= fence.length && !marker[2].trim())
				fence = null;
			result.push(line);
			continue;
		}
		if (fence || INDENTED_CODE.test(line)) {
			result.push(line);
			continue;
		}
		const at = lastMathDelimiter(line);
		const tail = at === -1 ? '' : line.slice(at + 2);
		if (tail.length > 0 && /^[ \t\u3000\u00a0]*\r?$/.test(tail)) {
			result.push(line.slice(0, at + 2) + (tail.endsWith('\r') ? '\r' : ''));
			continue;
		}
		result.push(line);
	}
	return result.join('\n');
}
