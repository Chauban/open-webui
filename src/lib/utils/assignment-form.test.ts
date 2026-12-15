import { describe, expect, it } from 'vitest';

import {
	applyTeachingDefaults,
	buildAssignmentPayload,
	getDefaultRubricCriteria,
	isSameRubric,
	rubricTotal,
	type AssignmentDraft
} from './assignment-form';

const t = (key: string) => key;

const draft = (overrides: Partial<AssignmentDraft> = {}): AssignmentDraft => ({
	photoTranscriptionEnabled: false,
	imageReadingEnabled: false,
	scoringMode: 'dimensions',
	title: '  Essay 1 ',
	description: ' Argue a point. ',
	dueAt: '2030-01-01T23:59',
	scoreMax: '10',
	coachingStyle: 'balanced',
	taskMode: 'from_scratch',
	challengeEnabled: false,
	challengeRounds: 3,
	challengeFocusKeys: ['criterion_1'],
	reflectionQuestions: [],
	rubricCriteria: [
		{ key: 'criterion_1', label: 'Ideas', maxScore: '6' },
		{ key: 'criterion_2', label: 'Structure', maxScore: '4' }
	],
	thinking: null,
	studentsChooseThinking: false,
	...overrides
});

describe('buildAssignmentPayload', () => {
	it('persists the teacher image switch for regular and argument preparation forms', async () => {
		const { preparationAssignment } = await import('$lib/apis/education/teaching');
		for (const enabled of [false, true]) {
			const value = draft({ imageReadingEnabled: enabled, photoTranscriptionEnabled: !enabled });
			expect(buildAssignmentPayload(value, t).payload?.photo_transcription_enabled).toBe(!enabled);
			expect(preparationAssignment(value, ['classroom']).photo_transcription_enabled).toBe(
				!enabled
			);
			expect(buildAssignmentPayload(value, t).payload?.image_reading_enabled).toBe(enabled);
			expect(preparationAssignment(value, ['classroom']).image_reading_enabled).toBe(enabled);
		}
	});
	it('trims text and drops challenge focus when the reader check is off', () => {
		const { payload, error } = buildAssignmentPayload(draft(), t);
		expect(error).toBeUndefined();
		expect(payload?.title).toBe('Essay 1');
		expect(payload?.description).toBe('Argue a point.');
		expect(payload?.score_max).toBe(10);
		expect(payload?.challenge_focus_keys).toEqual([]);
		expect(payload?.rubric_schema.criteria.map((criterion) => criterion.max_score)).toEqual([6, 4]);
	});

	it('keeps challenge focus when the reader check is on', () => {
		const { payload } = buildAssignmentPayload(draft({ challengeEnabled: true }), t);
		expect(payload?.challenge_focus_keys).toEqual(['criterion_1']);
	});

	it('drops the reader check for revise-draft assignments', () => {
		const { payload } = buildAssignmentPayload(
			draft({ taskMode: 'revise_argument', challengeEnabled: true }),
			t
		);
		expect(payload?.task_mode).toBe('revise_argument');
		expect(payload?.challenge_enabled).toBe(false);
		expect(payload?.challenge_focus_keys).toEqual([]);
	});

	it('reports the first problem in form order', () => {
		expect(buildAssignmentPayload(draft({ title: ' ' }), t).error).toBe(
			'Assignment title is required.'
		);
		expect(buildAssignmentPayload(draft({ dueAt: '' }), t).error).toBe(
			'Assignment due time is required.'
		);
		expect(buildAssignmentPayload(draft({ scoreMax: '9.5' }), t).error).toBe(
			'Maximum score must be a positive whole number.'
		);
		expect(buildAssignmentPayload(draft({ scoreMax: '12' }), t).error).toBe(
			'Rubric maximum scores must add up to the assignment maximum.'
		);
	});
});

describe('getDefaultRubricCriteria', () => {
	it('falls back to the built-in three criteria when the instance set none', () => {
		const criteria = getDefaultRubricCriteria({ revise_argument: [] }, 'revise_argument', t);
		expect(criteria.map((criterion) => criterion.label)).toEqual([
			'Ideas',
			'Structure',
			'Evidence'
		]);
		expect(rubricTotal(criteria)).toBe('100');
	});

	it('uses the instance default for that assignment type, with fresh keys', () => {
		const criteria = getDefaultRubricCriteria(
			{
				revise_argument: [
					{ label: '综述只写已有研究', max_score: 10 },
					{ label: '出处与参考文献', max_score: 15 }
				]
			},
			'revise_argument',
			t
		);
		expect(criteria).toEqual([
			{ key: 'criterion_1', label: '综述只写已有研究', maxScore: '10' },
			{ key: 'criterion_2', label: '出处与参考文献', maxScore: '15' }
		]);
		expect(rubricTotal(criteria)).toBe('25');
		expect(isSameRubric(criteria, getDefaultRubricCriteria(undefined, 'revise_argument', t))).toBe(
			false
		);
	});
});

describe('buildAssignmentPayload thinking', () => {
	it('sends no model params while the admin keeps thinking', () => {
		const { payload } = buildAssignmentPayload(draft({ thinking: 'off' }), t);
		expect(payload).not.toHaveProperty('model_params');
	});

	it('sends the teacher setting once delegated, without a student switch', () => {
		const { payload } = buildAssignmentPayload(
			draft({ thinking: 'off', studentsChooseThinking: true }),
			t,
			'teacher'
		);
		expect(payload?.model_params).toEqual({ thinking: 'off', students_choose_thinking: false });
	});

	it('needs an on level before students may switch thinking off', () => {
		const choose = (thinking) =>
			buildAssignmentPayload(draft({ thinking, studentsChooseThinking: true }), t, 'student');
		expect(choose(null).error).toBe('Pick the thinking level students switch on.');
		expect(choose('off').error).toBe('Pick the thinking level students switch on.');
		expect(choose('low').payload?.model_params).toEqual({
			thinking: 'low',
			students_choose_thinking: true
		});
	});
});

describe('applyTeachingDefaults', () => {
	const teachingConfig = (default_description: string) => ({
		task_mode: 'revise_argument' as const,
		version: 1,
		created_at: 1,
		prompt: '辅导提示词',
		default_description,
		scoring_mode: 'total' as const,
		score_max: 100,
		rubric_schema: { criteria: [] },
		reflection_questions: []
	});

	it('keeps a new draft description empty when default_description is empty', () => {
		const next = applyTeachingDefaults(draft({ description: '' }), teachingConfig(''));
		expect(next.description).toBe('');
	});

	it('preserves existing draft description when switching to a config with empty default_description', () => {
		const next = applyTeachingDefaults(
			draft({ description: '请分析第一段论证。' }),
			teachingConfig('')
		);
		expect(next.description).toBe('请分析第一段论证。');
	});
});
