import { describe, expect, test } from 'vitest';
import { configMatches, findReusableLanes, type TrialLane } from './trial-helpers';
import type { WorkbenchInput } from '$lib/apis/education/teaching';

const baseCandidate = {
	prompt: '提示词',
	model_id: 'model-pdf',
	thinking: 'medium' as const,
	template_version: 1,
	web_search: false
};

const baseInput = (): WorkbenchInput => ({
	comparison_mode: 'models',
	title: '题目',
	description: '要求',
	candidates: [baseCandidate],
	sample: '正文内容',
	sample_json: {
		type: 'doc',
		content: [{ type: 'writingImage', attrs: { materialId: 'm1', blockId: 'b1' } }]
	},
	sample_material_ids: ['m1'],
	image_reading_enabled: true
});

const makeLane = (overrides: Partial<TrialLane['trial']['state']> = {}): TrialLane => ({
	busy: false,
	partial: '',
	error: '',
	trial: {
		id: 'trial-1',
		preparation_id: 'prep-1',
		sequence: 1,
		config: {
			ai: baseCandidate,
			title: '题目',
			description: '要求'
		},
		state: {
			baseline: '正文内容',
			baseline_json: baseInput().sample_json,
			draft: '正文内容',
			draft_json: baseInput().sample_json,
			material_ids: ['m1'],
			image_reading_enabled: true,
			status: 'active',
			running_event_id: null,
			dialogue: [],
			...overrides
		},
		events: [
			{
				id: 'ev-1',
				sequence: 1,
				action: 'confirm',
				state: {} as any,
				call: { purpose: 'first_read', status: 'ready' }
			}
		]
	}
});

describe('trial-helpers multimodal matching', () => {
	test('configMatches distinguishes image_reading_enabled', () => {
		const a = baseInput();
		const b = { ...baseInput(), image_reading_enabled: false };
		expect(configMatches(a, baseInput())).toBe(true);
		expect(configMatches(a, b)).toBe(false);
	});

	test('findReusableLanes reuses matching image-only sample and rejects different image_reading_enabled or sample_json', () => {
		const imageOnlyInput: WorkbenchInput = {
			...baseInput(),
			sample: ''
		};
		const matchingLane = makeLane({ baseline: '', draft: '' });
		expect(findReusableLanes(imageOnlyInput, [matchingLane])).toHaveLength(1);

		const disabledLane = makeLane({ baseline: '', draft: '', image_reading_enabled: false });
		expect(findReusableLanes(imageOnlyInput, [disabledLane])).toHaveLength(0);

		const differentDocLane = makeLane({
			baseline: '',
			draft: '',
			baseline_json: { type: 'doc', content: [{ type: 'paragraph' }] }
		});
		expect(findReusableLanes(imageOnlyInput, [differentDocLane])).toHaveLength(0);
	});
});
