import { describe, expect, it } from 'vitest';
import { resolveChatModelIds } from './model-selection';

describe('chat model selection', () => {
	it('uses the current assignment model when reopening a chat with an older model', () => {
		const current = { id: 'current' };
		expect(resolveChatModelIds(['old'], [current], current)).toEqual(['current']);
	});

	it('preserves valid ordinary selections and clears unavailable ones', () => {
		expect(resolveChatModelIds(['a', 'old'], [{ id: 'a' }], null)).toEqual(['a', '']);
	});
});
