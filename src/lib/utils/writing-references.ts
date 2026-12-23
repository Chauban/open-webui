import type { WritingNode } from './writing-document';

/**
 * 参考文献标号与图号交叉引用的确定性检查。
 *
 * 定位是**纯提示辅助**：只报告问题，绝不拦截学生保存或提交。
 * 全部解析都在浏览器里完成，零 AI 成本、零网络请求。
 */

export type WritingCheckIssueKind =
	/** 正文引用了某个标号，但文末参考文献列表里没有这一条。 */
	| 'cited_but_missing'
	/** 列表里有这一条，但正文从未引用。 */
	| 'listed_but_uncited'
	/** 列表编号重复。 */
	| 'duplicate_entry'
	/** 列表编号跳号（1..最大编号之间缺了这些）。 */
	| 'gap_entry'
	/** 列表编号没有按升序排列。 */
	| 'out_of_order_entry'
	/** 正文提到「图 N」，但当前正文里没有第 N 张图（典型来源：删图后残留的图号）。 */
	| 'dangling_figure';

export type WritingCheckIssue = { kind: WritingCheckIssueKind; numbers: number[] };

export type WritingCheckInput = { text: string; imageCount: number };

export type WritingCheckReport = {
	/** 全文是否出现「参考文献 / References / 参考资料」标题行。 */
	hasReferenceHeading: boolean;
	citedNumbers: number[];
	entryNumbers: number[];
	imageCount: number;
	referencedFigures: number[];
	issues: WritingCheckIssue[];
};

const HEADING_WORDS = /^(?:参考文献|参考资料|References?|Bibliography)$/i;

/** 去掉标题行常见的装饰：前导 # > * - 与空白，结尾的 * # 与全半角冒号。 */
const stripDecoration = (line: string) =>
	line
		.replace(/^[\s>#*\-–—]+/, '')
		.replace(/[\s*#：:]+$/, '')
		.trim();

const isReferenceHeading = (line: string) => HEADING_WORDS.test(stripDecoration(line));

/** 文末条目编号：[1] / ［1］ / 1. / 1． / 1、 / （1） / (1)。 */
const ENTRY = /^\s*(?:\[(\d{1,4})\]|［(\d{1,4})］|(\d{1,4})\s*[.．、]|[（(](\d{1,4})[)）])/;

/** 正文方括号引用；全角 ［］ 同样识别。 */
const BRACKET = /\[([^\[\]\n]{1,80})\]|［([^［］\n]{1,80})］/g;

/** 方括号里必须是一串数字或数字区间，否则不是引用标号（例如 [注]、[文字](url)）。 */
const NUMERIC_LIST =
	/^\s*\d{1,4}(?:\s*[-–—~～]\s*\d{1,4})?(?:\s*[,，、;；]\s*\d{1,4}(?:\s*[-–—~～]\s*\d{1,4})?)*\s*$/;

/** 图号引用统一扫描；是否算数由前一个字符决定。 */
const FIGURE_TOKEN = /图\s{0,3}(\d{1,3})/g;

/** 明确提示词：如图 1 / 见图 1 / 参见图 1 / 详见图 1。 */
const FIGURE_CUES = '参见详见如见';

/**
 * 允许紧跟在「图 N」前面的汉字：介词、连词、代词与方位词（与图 3 相比、的图 3、上图 3）。
 * 其余汉字一律不算，避免把「地图 3」「插图 3」「卫星图 2」这类词误判成图号交叉引用。
 */
const FIGURE_ALLOWED_BEFORE =
	'与和及跟同对比从由在把被让给向往朝到自按据依以于至而则且或但并即若当为的了是有这那该本此其之中上下前后';

/** 学生已经手写的图号前缀；展示层不再叠加，避免出现「图 1 图 1」。 */
const CAPTION_NUMBER_PREFIX = /^\s*(?:图\s*\d{1,3}|Figure\s*\d{1,3}|Fig\.?\s*\d{1,3})/i;

export const captionHasFigurePrefix = (caption: string) =>
	CAPTION_NUMBER_PREFIX.test(caption ?? '');

/** 去掉围栏代码块与行内代码，避免把示例代码里的方括号当成引用标号。 */
const stripCode = (text: string) =>
	text
		.replace(/```[\s\S]*?```/g, '\n')
		.replace(/~~~[\s\S]*?~~~/g, '\n')
		.replace(/`[^`\n]*`/g, ' ');

const ascending = (values: number[]) => [...new Set(values)].sort((a, b) => a - b);

/** 参与缺号推算的最大条目编号；超过的按年份样式噪声忽略（如「2024. 某某」）。 */
const MAX_GAP_ENTRY_NUMBER = 500;
/** 单次最多提示的缺号个数。 */
const MAX_GAP_ISSUES = 20;

/** 展开「1, 3-5」这类标号串；任何看不懂的写法一律放弃，绝不猜测。 */
const expandCitation = (inner: string): number[] => {
	const numbers: number[] = [];
	for (const part of inner.split(/[,，、;；]/)) {
		const text = part.trim();
		const range = text.match(/^(\d{1,4})\s*[-–—~～]\s*(\d{1,4})$/);
		if (range) {
			const from = Number(range[1]);
			const to = Number(range[2]);
			// 倒序或跨度离谱的区间不猜，直接放弃整串，避免凭空造出一堆标号。
			if (to < from || to - from > 200) return [];
			for (let value = from; value <= to; value += 1) numbers.push(value);
			continue;
		}
		if (!/^\d{1,4}$/.test(text)) return [];
		numbers.push(Number(text));
	}
	return numbers;
};

const collectCitations = (body: string): number[] => {
	const numbers: number[] = [];
	for (const match of body.matchAll(BRACKET)) {
		const closing = match.index! + match[0].length;
		// Markdown 链接 [1](https://example.org) 不是引用标号。
		if (body[closing] === '(' || body[closing] === '（') continue;
		const inner = match[1] ?? match[2] ?? '';
		if (!NUMERIC_LIST.test(inner)) continue;
		numbers.push(...expandCitation(inner));
	}
	return ascending(numbers);
};

const collectEntries = (list: string): number[] => {
	const numbers: number[] = [];
	for (const line of list.split('\n')) {
		const match = line.match(ENTRY);
		if (match) numbers.push(Number(match[1] ?? match[2] ?? match[3] ?? match[4]));
	}
	return numbers;
};

const collectFigureReferences = (body: string): number[] => {
	const numbers: number[] = [];
	for (const match of body.matchAll(FIGURE_TOKEN)) {
		const start = match.index!;
		const before = start > 0 ? body[start - 1] : '';
		if (
			before === '' ||
			!/\p{Script=Han}/u.test(before) ||
			FIGURE_CUES.includes(before) ||
			FIGURE_ALLOWED_BEFORE.includes(before)
		) {
			numbers.push(Number(match[1]));
		}
	}
	return ascending(numbers);
};

/**
 * 从结构化稿件里取出检查输入。
 * 图注（writingImage 的内容）不参与扫描：图注里的「图 1」是图自己的编号，
 * 不是正文对图的交叉引用，扫进去会把每张图都误报成悬空图号。
 */
export function writingCheckInput(document: WritingNode): WritingCheckInput {
	let imageCount = 0;
	const parts: string[] = [];
	const visit = (node: WritingNode) => {
		if (node.type === 'writingImage') {
			imageCount += 1;
			parts.push('\n');
			return;
		}
		if (node.type === 'writingNote' || node.type === 'writingPlaceholder') return;
		if (node.type === 'codeBlock') {
			parts.push('\n');
			return;
		}
		if (node.type === 'text') {
			// 行内代码（marks 含 code）与围栏代码块一样不参与扫描：示例代码里的 [9] 不是引用标号。
			// 用空格顶替而不是直接丢弃，避免把前后文本粘成一个新的假标号。
			if (node.marks?.some((mark) => mark.type === 'code')) {
				parts.push(' ');
				return;
			}
			parts.push(node.text ?? '');
			return;
		}
		if (node.type === 'hardBreak') {
			parts.push('\n');
			return;
		}
		const block = node.type === 'paragraph' || node.type === 'heading';
		for (const child of node.content ?? []) visit(child);
		if (block) parts.push('\n');
	};
	visit(document);
	return { text: parts.join(''), imageCount };
}

/** 纯确定性检查：只报告问题，不改写稿件，也不做任何拦截。 */
export function checkWritingReferences(input: WritingCheckInput): WritingCheckReport {
	const lines = stripCode(input.text ?? '').split('\n');
	// 从文末向前找标题：正文里出现同名的独立行不能把它后面的正文当成参考文献列表。
	let headingIndex = -1;
	for (let index = lines.length - 1; index >= 0; index -= 1) {
		if (isReferenceHeading(lines[index])) {
			headingIndex = index;
			break;
		}
	}
	const hasReferenceHeading = headingIndex >= 0;
	const body = lines.slice(0, hasReferenceHeading ? headingIndex : lines.length).join('\n');
	const list = hasReferenceHeading ? lines.slice(headingIndex + 1).join('\n') : '';

	const citedNumbers = collectCitations(body);
	const entryNumbers = hasReferenceHeading ? collectEntries(list) : [];
	const referencedFigures = collectFigureReferences(body);
	const imageCount = Number.isFinite(input.imageCount) ? Math.max(0, input.imageCount) : 0;

	const issues: WritingCheckIssue[] = [];
	if (hasReferenceHeading) {
		const cited = new Set(citedNumbers);
		const entries = new Set(entryNumbers);

		const missing = citedNumbers.filter((number) => !entries.has(number));
		if (missing.length) issues.push({ kind: 'cited_but_missing', numbers: missing });

		const uncited = [...entries].filter((number) => !cited.has(number)).sort((a, b) => a - b);
		if (uncited.length) issues.push({ kind: 'listed_but_uncited', numbers: uncited });

		const counts = new Map<number, number>();
		for (const number of entryNumbers) counts.set(number, (counts.get(number) ?? 0) + 1);
		const duplicates = [...counts]
			.filter(([, count]) => count > 1)
			.map(([number]) => number)
			.sort((a, b) => a - b);
		if (duplicates.length) issues.push({ kind: 'duplicate_entry', numbers: duplicates });

		if (entryNumbers.length) {
			// 上限保护：列表区混进「2024. 某某」这类年份样式数字时，绝不能生成上千个缺号把面板撑爆。
			let max = 0;
			for (const number of entryNumbers) {
				if (number <= MAX_GAP_ENTRY_NUMBER && number > max) max = number;
			}
			const gaps: number[] = [];
			for (let number = 1; number <= max && gaps.length < MAX_GAP_ISSUES; number += 1) {
				if (!entries.has(number)) gaps.push(number);
			}
			if (gaps.length) issues.push({ kind: 'gap_entry', numbers: gaps });
		}

		if (entryNumbers.some((number, index) => index > 0 && number < entryNumbers[index - 1])) {
			issues.push({ kind: 'out_of_order_entry', numbers: [...entryNumbers] });
		}
	}

	const dangling = referencedFigures.filter((number) => number > imageCount);
	if (dangling.length) issues.push({ kind: 'dangling_figure', numbers: dangling });

	return {
		hasReferenceHeading,
		citedNumbers,
		entryNumbers,
		imageCount,
		referencedFigures,
		issues
	};
}
