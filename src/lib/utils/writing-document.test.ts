import { describe, expect, test } from 'vitest';
import { documentText, hasDocumentContent, textDocument } from './writing-document';

describe('writing document projection', () => {
	test('公式按 LaTeX 源码投影，AI 与字数统计都能感知', () => {
		expect(
			documentText({
				type: 'doc',
				content: [
					{
						type: 'paragraph',
						content: [
							{ type: 'text', text: '能量关系' },
							{ type: 'mathInline', attrs: { latex: 'E=mc^2' } }
						]
					},
					{ type: 'mathBlock', attrs: { latex: 'a^2+b^2=c^2' } }
				]
			} as any)
		).toBe('能量关系$E=mc^2$\n$$a^2+b^2=c^2$$');
	});

	test('只有公式的稿件也算有内容', () => {
		expect(
			hasDocumentContent({
				type: 'doc',
				content: [{ type: 'mathBlock', attrs: { latex: 'x^2' } }]
			} as any)
		).toBe(true);
		expect(hasDocumentContent(textDocument(''))).toBe(false);
	});
});
