import { expect, test } from 'vitest';
import { textDocument } from './writing-document';
import {
	captionHasFigurePrefix,
	checkWritingReferences,
	writingCheckInput,
	type WritingCheckIssueKind
} from './writing-references';

const kinds = (report: ReturnType<typeof checkWritingReferences>): WritingCheckIssueKind[] =>
	report.issues.map((issue) => issue.kind);

const numbersOf = (
	report: ReturnType<typeof checkWritingReferences>,
	kind: WritingCheckIssueKind
) => report.issues.find((issue) => issue.kind === kind)?.numbers ?? [];

test('识别正文常见标号写法并展开区间', () => {
	const report = checkWritingReferences({
		text: [
			'研究支持这一判断 [1]。',
			'另有研究 [1,2] 与后续工作 [1-3] 以及 [1, 3-5]。',
			'全角写法 ［2］ 与 en dash 区间 [4–5] 同样识别。'
		].join('\n'),
		imageCount: 0
	});
	expect(report.citedNumbers).toEqual([1, 2, 3, 4, 5]);
	expect(report.hasReferenceHeading).toBe(false);
});

test('Markdown 链接与非数字方括号不会被当成引用标号', () => {
	const report = checkWritingReferences({
		text: '见 [1](https://example.org/a) 与 [注]、[参见上文]、[a1]、[1a]。',
		imageCount: 0
	});
	expect(report.citedNumbers).toEqual([]);
});

test('代码块与行内代码里的方括号不参与检查', () => {
	const report = checkWritingReferences({
		text: ['正文引用 [1]。', '```', '示例 [9] 在代码里', '```', '行内 `[8]` 也不算。'].join('\n'),
		imageCount: 0
	});
	expect(report.citedNumbers).toEqual([1]);
});

test('行内代码（code 标记）的文本节点不参与检查', () => {
	const document = {
		type: 'doc',
		content: [
			{
				type: 'paragraph',
				content: [
					{ type: 'text', text: '正文引用 [1]，示例 ' },
					{ type: 'text', text: '[9] 与 [8]', marks: [{ type: 'code' }] },
					{ type: 'text', text: ' 不算。' }
				]
			}
		]
	};
	expect(checkWritingReferences(writingCheckInput(document)).citedNumbers).toEqual([1]);
});

test('正文里出现同名标题行时以文末最后一个为准', () => {
	const report = checkWritingReferences({
		text: ['参考文献', '正文引用 [1]，这一行在真正标题之前。', '参考文献', '[1] 条目一'].join('\n'),
		imageCount: 0
	});
	expect(report.hasReferenceHeading).toBe(true);
	expect(report.citedNumbers).toEqual([1]);
	expect(report.entryNumbers).toEqual([1]);
	expect(report.issues).toEqual([]);
});

test('列表里混进年份样式编号时不生成上千个缺号', () => {
	const report = checkWritingReferences({
		text: ['正文引用 [1]。', '参考文献', '[1] 条目一', '2024. 某篇论文'].join('\n'),
		imageCount: 0
	});
	expect(report.entryNumbers).toEqual([1, 2024]);
	expect(numbersOf(report, 'gap_entry')).toEqual([]);
});

test('缺号提示单次最多 20 个', () => {
	const report = checkWritingReferences({
		text: ['参考文献', '[1] 条目一', '[100] 条目一百'].join('\n'),
		imageCount: 0
	});
	expect(numbersOf(report, 'gap_entry')).toEqual(Array.from({ length: 20 }, (_, i) => i + 2));
});

test('识别文末参考文献标题与多种条目编号', () => {
	const report = checkWritingReferences({
		text: [
			'正文引用 [1]、[2] 与 [3]。',
			'参考文献',
			'[1] 张三. 标题一. 2020.',
			'2. 李四. 标题二. 2021.',
			'（3）王五. 标题三. 2022.'
		].join('\n'),
		imageCount: 0
	});
	expect(report.hasReferenceHeading).toBe(true);
	expect(report.entryNumbers).toEqual([1, 2, 3]);
	expect(report.issues).toEqual([]);
});

test('标题行允许 # 前缀、**加粗** 与全半角冒号', () => {
	for (const heading of [
		'参考文献',
		'## 参考文献',
		'**参考文献**',
		'参考文献：',
		'References',
		'参考资料'
	]) {
		expect(
			checkWritingReferences({ text: `正文 [1]。\n${heading}\n[1] 条目`, imageCount: 0 })
				.hasReferenceHeading
		).toBe(true);
	}
});

test('没有参考文献标题时温和提示，不误报缺失与未引用', () => {
	const report = checkWritingReferences({ text: '正文引用 [1] 与 [2]。', imageCount: 0 });
	expect(report.hasReferenceHeading).toBe(false);
	expect(report.entryNumbers).toEqual([]);
	// 没有标题就不核对：不能满屏红字。
	expect(report.issues).toEqual([]);
});

test('报告正文引用了但列表缺失的标号', () => {
	const report = checkWritingReferences({
		text: '正文引用 [1] 与 [3]。\n参考文献\n[1] 条目一',
		imageCount: 0
	});
	expect(numbersOf(report, 'cited_but_missing')).toEqual([3]);
});

test('报告列表存在但正文未引用的条目', () => {
	const report = checkWritingReferences({
		text: '正文只引用 [1]。\n参考文献\n[1] 条目一\n[2] 条目二',
		imageCount: 0
	});
	expect(numbersOf(report, 'listed_but_uncited')).toEqual([2]);
});

test('报告列表编号重复、跳号与乱序', () => {
	const report = checkWritingReferences({
		text: '正文引用 [1] 与 [3]。\n参考文献\n[1] 条目一\n[3] 条目三\n[1] 重复条目',
		imageCount: 0
	});
	expect(numbersOf(report, 'duplicate_entry')).toEqual([1]);
	expect(numbersOf(report, 'gap_entry')).toEqual([2]);
	expect(kinds(report)).toContain('out_of_order_entry');
});

test('乱序列表按出现顺序原样给出，方便学生对照', () => {
	const report = checkWritingReferences({
		text: '正文引用 [1] 与 [2]。\n参考文献\n[2] 条目二\n[1] 条目一',
		imageCount: 0
	});
	expect(numbersOf(report, 'out_of_order_entry')).toEqual([2, 1]);
});

test('倒序或跨度离谱的区间不猜，整串放弃', () => {
	const report = checkWritingReferences({ text: '引用 [5-1] 与 [1-9999]。', imageCount: 0 });
	expect(report.citedNumbers).toEqual([]);
});

test('正文图号交叉引用与图片总数一致时不报告', () => {
	const report = checkWritingReferences({
		text: '如图 1 所示，另见图 2 与图 3。',
		imageCount: 3
	});
	expect(report.referencedFigures).toEqual([1, 2, 3]);
	expect(report.issues).toEqual([]);
});

test('删图后残留的图号被标为悬空', () => {
	const report = checkWritingReferences({
		text: '如图 1 所示。上一稿的「图 3」已经删掉，但这句话还在。',
		imageCount: 1
	});
	expect(report.referencedFigures).toEqual([1, 3]);
	expect(numbersOf(report, 'dangling_figure')).toEqual([3]);
});

test('「地图 3」这类词不会被误判成图号', () => {
	const report = checkWritingReferences({
		text: '对照地图 3、插图 2、附图 4、卫星图 5 与流程图 6。',
		imageCount: 0
	});
	expect(report.referencedFigures).toEqual([]);
});

test('介词、连词与方位词后面的裸图号算交叉引用', () => {
	const report = checkWritingReferences({
		text: '与图 1 相比，的图 2、上图 3、从图 4 可以看出。',
		imageCount: 4
	});
	expect(report.referencedFigures).toEqual([1, 2, 3, 4]);
	expect(report.issues).toEqual([]);
});

test('带提示词的图号引用即使紧跟汉字也能识别', () => {
	const report = checkWritingReferences({ text: '数据如图 4 所示。', imageCount: 1 });
	expect(report.referencedFigures).toEqual([4]);
	expect(numbersOf(report, 'dangling_figure')).toEqual([4]);
});

test('图号检查不依赖参考文献标题是否存在', () => {
	const report = checkWritingReferences({ text: '见图 2。', imageCount: 1 });
	expect(report.hasReferenceHeading).toBe(false);
	expect(numbersOf(report, 'dangling_figure')).toEqual([2]);
});

test('图注里的「图 1」不算正文交叉引用', () => {
	const document = {
		type: 'doc',
		content: [
			{ type: 'paragraph', content: [{ type: 'text', text: '正文如图 1 所示。' }] },
			{
				type: 'writingImage',
				attrs: { materialId: 'm', blockId: 'b' },
				content: [{ type: 'text', text: '图 1 实验装置' }]
			},
			{
				type: 'writingImage',
				attrs: { materialId: 'm', blockId: 'c' },
				content: [{ type: 'text', text: '图 2 对照组' }]
			}
		]
	};
	const input = writingCheckInput(document);
	expect(input.imageCount).toBe(2);
	expect(input.text).not.toContain('实验装置');
	const report = checkWritingReferences(input);
	expect(report.referencedFigures).toEqual([1]);
	expect(report.issues).toEqual([]);
});

test('写作占位与注释节点不参与检查输入', () => {
	const document = {
		type: 'doc',
		content: [
			{ type: 'paragraph', content: [{ type: 'text', text: '正文 [1]。' }] },
			{ type: 'writingPlaceholder', attrs: { label: '[9] 占位' } },
			{ type: 'writingNote', attrs: { label: '1', note: '[8] 注释' } }
		]
	};
	const input = writingCheckInput(document);
	expect(input.text).toBe('正文 [1]。\n');
	expect(checkWritingReferences(input).citedNumbers).toEqual([1]);
});

test('纯文本稿件也能取到检查输入', () => {
	expect(writingCheckInput(textDocument('第一行\n第二行'))).toEqual({
		text: '第一行\n第二行\n',
		imageCount: 0
	});
});

test('学生已手写的图号前缀不会重复叠加', () => {
	for (const caption of [
		'图 1 实验装置',
		'图1 实验装置',
		' Figure 2 setup',
		'Fig. 3 对照',
		'图 12'
	]) {
		expect(captionHasFigurePrefix(caption)).toBe(true);
	}
	for (const caption of ['实验装置', '示意图', '第一张图', '', '图表说明']) {
		expect(captionHasFigurePrefix(caption)).toBe(false);
	}
});

test('空稿件不报告任何问题', () => {
	expect(checkWritingReferences({ text: '', imageCount: 0 })).toEqual({
		hasReferenceHeading: false,
		citedNumbers: [],
		entryNumbers: [],
		imageCount: 0,
		referencedFigures: [],
		issues: []
	});
});
