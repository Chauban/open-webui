import { Schema } from 'prosemirror-model';
import { describe, expect, test } from 'vitest';
import {
	anchorQuoteInText,
	contextAround,
	extractQuotedSegments,
	findQuoteRange,
	uniqueQuotes
} from './writing-anchor';

const schema = new Schema({
	nodes: {
		doc: { content: 'block+' },
		paragraph: { content: 'inline*', group: 'block' },
		text: { group: 'inline' },
		mathInline: { group: 'inline', inline: true, atom: true, attrs: { latex: { default: '' } } },
		mathBlock: { group: 'block', atom: true, attrs: { latex: { default: '' } } }
	},
	marks: { bold: {} }
});

const build = (json: any) => schema.nodeFromJSON(json);

const document = () =>
	build({
		type: 'doc',
		content: [
			{
				type: 'paragraph',
				content: [
					{ type: 'text', text: '前文，' },
					{ type: 'text', text: '理由和证据之间', marks: [{ type: 'bold' }] },
					{ type: 'text', text: '仍有需要解释的联系。' }
				]
			},
			{ type: 'paragraph', content: [{ type: 'text', text: '第二段。' }] }
		]
	});

describe('writing anchor extraction', () => {
	test('提取中文、英文引号与 Markdown 引用行里的原句', () => {
		expect(
			extractQuotedSegments(
				'你说「理由和证据之间仍有需要解释的联系」，另外 "a quoted english sentence" 也算。'
			)
		).toEqual(['理由和证据之间仍有需要解释的联系', 'a quoted english sentence']);
		expect(extractQuotedSegments('> 引用行里的原句\n普通段落')).toEqual(['引用行里的原句']);
		expect(extractQuotedSegments('『另一处引用』')).toEqual(['另一处引用']);
	});

	test('过滤过短词条并按出现顺序去重', () => {
		expect(extractQuotedSegments('「好」和「理由和证据之间」')).toEqual(['理由和证据之间']);
		expect(uniqueQuotes(['重复的原句', '重复的原句', '短'])).toEqual(['重复的原句']);
	});
});

describe('writing anchor lookup', () => {
	test('跨加粗标记定位并返回真实位置区间', () => {
		const node = document();
		const range = findQuoteRange(node, '理由和证据之间仍有需要解释的联系');
		expect(range).not.toBeNull();
		expect(node.textBetween(range!.from, range!.to)).toBe('理由和证据之间仍有需要解释的联系');
	});

	test('空白与标点差异仍然命中同一句', () => {
		const node = document();
		const range = findQuoteRange(node, '理由和证据之间， 仍有需要解释的联系');
		expect(range).not.toBeNull();
		expect(node.textBetween(range!.from, range!.to)).toContain('理由和证据之间');
	});

	test('原句被改写、跨段落或过短时不返回位置', () => {
		const node = document();
		expect(findQuoteRange(node, '理由和证据之间已经补上了联系')).toBeNull();
		expect(findQuoteRange(node, '前文第二段')).toBeNull();
		expect(findQuoteRange(node, '前文')).toBeNull();
	});
});

describe('formula nodes in the draft', () => {
	test('行内公式不会被当成空字符跨越命中', () => {
		const node = build({
			type: 'doc',
			content: [
				{
					type: 'paragraph',
					content: [
						{ type: 'text', text: '甲' },
						{ type: 'mathInline', attrs: { latex: 'x' } },
						{ type: 'text', text: '乙' }
					]
				}
			]
		});
		expect(findQuoteRange(node, '甲乙')).toBeNull();
	});

	test('含公式源码的原句可以定位到整个公式节点', () => {
		const node = build({
			type: 'doc',
			content: [
				{
					type: 'paragraph',
					content: [
						{ type: 'text', text: '甲' },
						{ type: 'mathInline', attrs: { latex: 'x' } },
						{ type: 'text', text: '乙' }
					]
				}
			]
		});
		const range = findQuoteRange(node, '甲$x$乙');
		expect(range).not.toBeNull();
		expect(JSON.stringify(node.slice(range!.from, range!.to).toJSON())).toContain('mathInline');
	});

	test('块级公式按块边界处理，不会跨块命中', () => {
		const node = build({
			type: 'doc',
			content: [
				{ type: 'paragraph', content: [{ type: 'text', text: '甲' }] },
				{ type: 'mathBlock', attrs: { latex: 'x' } },
				{ type: 'paragraph', content: [{ type: 'text', text: '乙' }] }
			]
		});
		expect(findQuoteRange(node, '甲乙')).toBeNull();
		const range = findQuoteRange(node, '$$x$$');
		expect(range).not.toBeNull();
		expect(node.slice(range!.from, range!.to).content.firstChild?.type.name).toBe('mathBlock');
	});
});

describe('snapshot fallback', () => {
	test('只在标点不同的时候回退到快照原文', () => {
		expect(anchorQuoteInText('有研究认为，环境有利于学习。', '有研究认为环境有利于学习')).toBe(
			'有研究认为，环境有利于学习'
		);
		expect(anchorQuoteInText('环境不利于学习。', '环境有利于学习')).toBeNull();
		expect(anchorQuoteInText('甲，乙。甲，乙。', '甲乙')).toBeNull();
	});

	test('给出快照里原句的上下文摘要', () => {
		const source = '开头一句。有研究认为，环境有利于学习。结尾一句。';
		expect(contextAround(source, '有研究认为环境有利于学习', 4)).toContain('环境有利于学习');
	});
});
