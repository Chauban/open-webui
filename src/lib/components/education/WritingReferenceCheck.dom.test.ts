// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test } from 'vitest';
import WritingReferenceCheck from './WritingReferenceCheck.svelte';

afterEach(cleanup);

// 面板只做提示：文案里必须写明「不会阻止保存或提交」，且不给任何按钮。
const i18n = () =>
	new Map([
		[
			'i18n',
			readable({
				t: (key: string, options?: Record<string, unknown>) => {
					if (!options) return key;
					return key.replace(/{{(\w+)}}/g, (_match, name) => String(options[name]));
				}
			})
		]
	]);

const paragraph = (text: string) => ({ type: 'paragraph', content: [{ type: 'text', text }] });

test('没有参考文献标题时只温和提示，不列问题', () => {
	render(WritingReferenceCheck, {
		props: { content: { type: 'doc', content: [paragraph('正文引用 [1]。')] } },
		context: i18n()
	});
	expect(screen.getByTestId('reference-check-no-heading').textContent).toContain(
		'未检测到文末参考文献标题'
	);
	expect(screen.queryByRole('list')).toBeNull();
	expect(screen.getByTestId('writing-reference-check').textContent).toContain(
		'仅作提示，不会阻止保存或提交。'
	);
	expect(screen.queryByRole('button')).toBeNull();
});

test('参考文献齐全时不报告问题', () => {
	render(WritingReferenceCheck, {
		props: {
			content: {
				type: 'doc',
				content: [
					paragraph('正文引用 [1] 与 [2]。'),
					paragraph('参考文献'),
					paragraph('[1] 条目一'),
					paragraph('[2] 条目二')
				]
			}
		},
		context: i18n()
	});
	expect(screen.getByTestId('reference-check-ok').textContent).toContain(
		'没有发现引用或图号问题。'
	);
});

test('逐类列出引用与图号问题', () => {
	render(WritingReferenceCheck, {
		props: {
			content: {
				type: 'doc',
				content: [
					paragraph('正文引用 [1] 与 [4]，另见图 2。'),
					paragraph('参考文献'),
					paragraph('[1] 条目一'),
					paragraph('[3] 条目三')
				]
			}
		},
		context: i18n()
	});
	expect(screen.getByTestId('reference-issue-cited_but_missing').textContent).toContain('4');
	expect(screen.getByTestId('reference-issue-listed_but_uncited').textContent).toContain('3');
	expect(screen.getByTestId('reference-issue-gap_entry').textContent).toContain('2');
	expect(screen.getByTestId('reference-issue-dangling_figure').textContent).toContain('2');
	expect(screen.queryByTestId('reference-check-ok')).toBeNull();
});

test('图注里的图号不会把自己报成悬空引用', () => {
	render(WritingReferenceCheck, {
		props: {
			content: {
				type: 'doc',
				content: [
					paragraph('正文如图 1 所示。'),
					{
						type: 'writingImage',
						attrs: { materialId: 'm', blockId: 'b' },
						content: [{ type: 'text', text: '图 1 实验装置' }]
					}
				]
			}
		},
		context: i18n()
	});
	expect(screen.queryByTestId('reference-issue-dangling_figure')).toBeNull();
});

test('空稿件不报告问题', () => {
	render(WritingReferenceCheck, { props: { content: null }, context: i18n() });
	expect(screen.getByTestId('reference-check-no-heading')).toBeTruthy();
});

test('没有参考文献标题但有图号问题时，核对未发生的提示不被吞掉', () => {
	render(WritingReferenceCheck, {
		props: { content: { type: 'doc', content: [paragraph('正文见图 2。')] } },
		context: i18n()
	});
	expect(screen.getByTestId('reference-check-no-heading').textContent).toContain(
		'未检测到文末参考文献标题'
	);
	expect(screen.getByTestId('reference-issue-dangling_figure')).toBeTruthy();
});
