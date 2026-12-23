import type { Node as ProseMirrorNode } from 'prosemirror-model';

/** 一条可定位的原句在当前文档里的 ProseMirror 位置区间。 */
export type AnchorRange = { from: number; to: number };

/** 过短的词条（单个词、标点）不作为可定位原句，避免满屏误命中。 */
export const MIN_QUOTE_LENGTH = 4;
const MAX_QUOTE_LENGTH = 200;

/**
 * AI 反馈里引用学生原句的常见写法：中文直角引号、中文弯引号、英文引号与 Markdown 引用行。
 * 提取只做识别，不改写任何反馈文本。
 */
const QUOTE_PATTERNS: RegExp[] = [
	/「([^「」\n]+)」/g,
	/『([^『』\n]+)』/g,
	/“([^“”\n]+)”/g,
	/‘([^‘’\n]+)’/g,
	/"([^"\n]+)"/g,
	/^\s{0,3}>\s?(.+)$/gm
];

const isBoundary = (char: string) => /\s/.test(char) || /\p{P}/u.test(char);

// 全部按 UTF-16 码元处理：ProseMirror 位置与字符串下标必须用同一套计数。
const normalizeQuote = (quote: string) => {
	let result = '';
	for (let index = 0; index < (quote ?? '').length; index += 1) {
		const char = quote[index];
		if (char && !isBoundary(char)) result += char;
	}
	return result;
};

const usable = (quote: string) =>
	quote.length >= MIN_QUOTE_LENGTH && quote.length <= MAX_QUOTE_LENGTH;

/** 从一段 AI 反馈文本里提取可定位的原句片段，按出现顺序去重。 */
export const extractQuotedSegments = (text: string): string[] => {
	if (!text) return [];
	const found: string[] = [];
	for (const pattern of QUOTE_PATTERNS) {
		for (const match of text.matchAll(pattern)) {
			const candidate = (match[1] ?? '').trim();
			if (usable(candidate)) found.push(candidate);
		}
	}
	return uniqueQuotes(found);
};

/** 去掉重复原句，保留第一次出现的顺序。 */
export const uniqueQuotes = (quotes: string[]): string[] => {
	const seen = new Set<string>();
	const result: string[] = [];
	for (const quote of quotes) {
		const candidate = (quote ?? '').trim();
		if (!usable(candidate) || seen.has(candidate)) continue;
		seen.add(candidate);
		result.push(candidate);
	}
	return result;
};

type Entry = { char: string; pos: number | null };

/**
 * 逐字符建立「纯文本 → ProseMirror 位置」映射。块边界写入不可跨越的哨兵，
 * 因此原句不会跨段落命中；加粗、斜体等行内标记不影响定位。
 */
const documentEntries = (doc: ProseMirrorNode): Entry[] => {
	const entries: Entry[] = [];
	doc.descendants((node, pos) => {
		if (node.isText) {
			const text = node.text ?? '';
			for (let index = 0; index < text.length; index += 1) {
				entries.push({ char: text[index], pos: pos + index });
			}
			return false;
		}
		if (node.type.name === 'mathInline' || node.type.name === 'mathBlock') {
			// 公式按 LaTeX 源码参与匹配，位置统一落在节点起点：命中区间正好覆盖整个公式节点。
			// 不这样处理的话 `A<公式>B` 会被当成 `AB` 误命中，含公式的原句则永远定位不到。
			if (node.isBlock) entries.push({ char: '', pos: null });
			const latex = (node.attrs?.latex as string) ?? '';
			const source = node.type.name === 'mathInline' ? `$${latex}$` : `$$${latex}$$`;
			for (let index = 0; index < source.length; index += 1) {
				entries.push({ char: source[index], pos });
			}
			return false;
		}
		if (node.isBlock) entries.push({ char: '', pos: null });
		return true;
	});
	return entries;
};

/**
 * 在当前文档里定位原句：先做精确匹配，再做空白／标点容错匹配。
 * 学生已经改写原句时返回 null，由调用方给出「可能已被修改」的提示。
 */
export const findQuoteRange = (doc: ProseMirrorNode, quote: string): AnchorRange | null => {
	const needle = normalizeQuote(quote);
	if (!usable(quote ?? '') || !needle) return null;
	const entries = documentEntries(doc);
	const kept: number[] = [];
	for (const [index, entry] of entries.entries()) {
		if (entry.pos !== null && entry.char && !isBoundary(entry.char)) kept.push(index);
	}
	const haystack = kept.map((index) => entries[index].char).join('');
	const start = haystack.indexOf(needle);
	if (start < 0) return null;
	const first = kept[start];
	const last = kept[start + needle.length - 1];
	// 跨越块边界的命中不是同一句原句，宁可提示已修改也不给错误位置。
	for (let index = first; index <= last; index += 1) {
		if (entries[index].pos === null) return null;
	}
	return { from: entries[first].pos!, to: entries[last].pos! + 1 };
};

/**
 * 版本快照回退：在阅读当时的稿件文本里找原句，返回真实存在的片段。
 * 只容忍空白与标点差异，改过词就返回 null。
 */
export const anchorQuoteInText = (source: string, quote: string): string | null => {
	if (!source || !quote) return null;
	if (source.includes(quote)) return quote;
	const positions: number[] = [];
	const normalized: string[] = [];
	for (let index = 0; index < source.length; index += 1) {
		const char = source[index];
		if (char && !isBoundary(char)) {
			positions.push(index);
			normalized.push(char);
		}
	}
	const needle = normalizeQuote(quote);
	if (!needle) return null;
	const haystack = normalized.join('');
	const start = haystack.indexOf(needle);
	if (start < 0 || haystack.indexOf(needle, start + 1) >= 0) return null;
	return source.slice(positions[start], positions[start + needle.length - 1] + 1);
};

/** 快照里原句前后的一小段上下文，用于「原句可能已被修改」时的对照摘要。 */
export const contextAround = (source: string, quote: string, radius = 24): string => {
	const anchor = anchorQuoteInText(source, quote);
	if (!anchor) return '';
	const index = source.indexOf(anchor);
	const start = Math.max(0, index - radius);
	const end = Math.min(source.length, index + anchor.length + radius);
	return `${start > 0 ? '…' : ''}${source.slice(start, end)}${end < source.length ? '…' : ''}`;
};
