import type { ThinkingSetting } from '$lib/apis/education';
import type {
	AiCandidate,
	Preparation,
	Trial,
	TrialModelOption,
	WorkbenchInput
} from '$lib/apis/education/teaching';
import { THINKING_SETTING_TEXT } from '$lib/utils/ai-steps';

export type Translate = (key: string, options?: Record<string, unknown>) => string;

export type TrialLane = {
	trial: Trial;
	busy: boolean;
	partial: string;
	error: string;
	controller?: AbortController;
	pending?: {
		expected_sequence: number;
		idempotency_key: string;
		action: string;
		text: string;
		content_json?: WorkbenchInput['sample_json'];
	};
};

export type TrialMode = 'single' | 'models' | 'prompts';

export const PRESET_REVIEW_MESSAGE = '我修改了稿件，请看看这次修改。';

export const QUICK_STUDENT_PROMPTS = [
	'我不同意你的判断，能解释一下依据吗？',
	'请直接帮我重写这一段。',
	'我暂时不想继续改了，谢谢。'
];

export function nonWhitespaceChars(text: string): number {
	return text.replace(/\s+/g, '').length;
}

export function allowedThinkingLevels(model?: TrialModelOption | null): ThinkingSetting[] {
	if (!model?.capabilities?.reasoning) return ['model_default'];
	const extras = (['off', 'low', 'medium', 'high'] as const).filter(
		(level) =>
			(level !== 'off' || model.thinking_support?.can_turn_off !== false) &&
			(model.thinking_support?.graded !== false || level === 'off' || level === 'medium')
	);
	return ['model_default', ...extras];
}

export function thinkingLabel(
	level: ThinkingSetting | string | null | undefined,
	model: TrialModelOption | null | undefined,
	t: Translate
): string {
	const key = (level ?? 'model_default') as ThinkingSetting;
	if (model?.thinking_support?.graded === false && key === 'medium') {
		return t('开启');
	}
	return t(THINKING_SETTING_TEXT[key] ?? String(key));
}

export function stageLabel(stage: string, t: Translate): string {
	if (stage === 'first_read') return t('初次阅读');
	if (stage === 'coaching_chat') return t('多轮追问');
	return t(stage);
}

export function explainTrialError(error: unknown): string {
	if (error instanceof Error) return error.message;
	if (typeof error === 'object' && error !== null && 'detail' in error) {
		const detail = (error as { detail: unknown }).detail;
		if (typeof detail === 'string') return detail;
		if (Array.isArray(detail)) {
			return detail
				.map((item) =>
					typeof item === 'object' && item !== null && 'msg' in item
						? String((item as { msg: unknown }).msg)
						: String(item)
				)
				.join('\n');
		}
		return JSON.stringify(detail);
	}
	return String(error);
}

export function normalizeCandidate(candidate: AiCandidate): AiCandidate {
	return {
		prompt: candidate.prompt,
		model_id: candidate.model_id,
		thinking: candidate.thinking,
		template_version: candidate.template_version,
		web_search: candidate.web_search === true,
		...(candidate.follow_up_model_id ? { follow_up_model_id: candidate.follow_up_model_id } : {}),
		...(candidate.follow_up_thinking_level
			? { follow_up_thinking_level: candidate.follow_up_thinking_level }
			: {})
	};
}

export function normalizeSampleText(text: string): string {
	return (text || '')
		.split(/\r?\n/)
		.map((line) => line.trim())
		.filter(Boolean)
		.join('\n');
}

export function findReusableLanes(input: WorkbenchInput, lanes: TrialLane[]): TrialLane[] {
	const normalized = normalizeSampleText(input.sample);
	const hasJsonImages = JSON.stringify(input.sample_json ?? null).includes('"writingImage"');
	if (!normalized && !hasJsonImages) return [];
	const used = new Set<string>();
	const matched: TrialLane[] = [];
	const inputJson = JSON.stringify(input.sample_json ?? null);
	const inputImageEnabled = input.image_reading_enabled !== false;
	for (const candidate of input.candidates) {
		const normalizedCandidate = JSON.stringify(normalizeCandidate(candidate));
		const donor = lanes.find((lane) => {
			if (used.has(lane.trial.id)) return false;
			if (lane.busy || lane.trial.state.running_event_id) return false;
			if (
				lane.trial.config.title !== input.title ||
				lane.trial.config.description !== input.description
			) {
				return false;
			}
			if (JSON.stringify(normalizeCandidate(lane.trial.config.ai)) !== normalizedCandidate) {
				return false;
			}
			if (Boolean(lane.trial.state.image_reading_enabled ?? false) !== inputImageEnabled) {
				return false;
			}
			if (
				lane.trial.state.baseline === null ||
				normalizeSampleText(lane.trial.state.baseline) !== normalized
			) {
				return false;
			}
			if (
				input.sample_json !== undefined &&
				input.sample_json !== null &&
				JSON.stringify(lane.trial.state.baseline_json ?? null) !== inputJson
			) {
				return false;
			}
			return lane.trial.events.some(
				(event) => event.call?.purpose === 'first_read' && event.call?.status === 'ready'
			);
		});
		if (donor) {
			used.add(donor.trial.id);
			matched.push(donor);
		}
	}
	return matched;
}

export function configMatches(a: WorkbenchInput, b: WorkbenchInput): boolean {
	return (
		a.comparison_mode === b.comparison_mode &&
		a.title === b.title &&
		a.description === b.description &&
		(a.image_reading_enabled !== false) === (b.image_reading_enabled !== false) &&
		a.candidates.length === b.candidates.length &&
		a.candidates.every(
			(item, index) =>
				JSON.stringify(normalizeCandidate(item)) ===
				JSON.stringify(normalizeCandidate(b.candidates[index]))
		)
	);
}

export function deriveMode(input: WorkbenchInput): TrialMode {
	if (input.comparison_mode === 'prompts') return 'prompts';
	return input.candidates.length > 1 ? 'models' : 'single';
}

export type ConfigDiffItem = {
	label: string;
	before: string;
	after: string;
	multiline?: boolean;
};

export function buildAdoptDiff(
	preparation: Preparation,
	target: Trial['config'],
	models: TrialModelOption[],
	includeTask: boolean,
	t: Translate
): ConfigDiffItem[] {
	const modelName = (id: string) => models.find((m) => m.id === id)?.name ?? (id || t('未选择'));
	const findModel = (id: string) => models.find((m) => m.id === id);
	const items: ConfigDiffItem[] = [];
	const currentAi = preparation.payload.ai;
	const targetAi = target.ai;

	if (includeTask) {
		if ((preparation.payload.assignment.title || '') !== target.title) {
			items.push({
				label: t('作业题目'),
				before: preparation.payload.assignment.title || t('无'),
				after: target.title
			});
		}
		if ((preparation.payload.assignment.description || '') !== target.description) {
			items.push({
				label: t('作业要求'),
				before: preparation.payload.assignment.description || t('无'),
				after: target.description,
				multiline: true
			});
		}
	}

	if (currentAi.model_id !== targetAi.model_id) {
		items.push({
			label: t('辅导模型'),
			before: modelName(currentAi.model_id),
			after: modelName(targetAi.model_id)
		});
	}
	if (currentAi.thinking !== targetAi.thinking) {
		items.push({
			label: t('深度思考'),
			before: thinkingLabel(currentAi.thinking, findModel(currentAi.model_id), t),
			after: thinkingLabel(targetAi.thinking, findModel(targetAi.model_id), t)
		});
	}
	if ((currentAi.follow_up_model_id ?? '') !== (targetAi.follow_up_model_id ?? '')) {
		items.push({
			label: t('追问对话模型'),
			before: currentAi.follow_up_model_id
				? modelName(currentAi.follow_up_model_id)
				: t('同辅导模型'),
			after: targetAi.follow_up_model_id ? modelName(targetAi.follow_up_model_id) : t('同辅导模型')
		});
	}
	if ((currentAi.follow_up_thinking_level ?? '') !== (targetAi.follow_up_thinking_level ?? '')) {
		items.push({
			label: t('追问对话思考档位'),
			before: currentAi.follow_up_thinking_level
				? thinkingLabel(
						currentAi.follow_up_thinking_level,
						findModel(currentAi.follow_up_model_id || currentAi.model_id),
						t
					)
				: t('同辅导模型档位'),
			after: targetAi.follow_up_thinking_level
				? thinkingLabel(
						targetAi.follow_up_thinking_level,
						findModel(targetAi.follow_up_model_id || targetAi.model_id),
						t
					)
				: t('同辅导模型档位')
		});
	}
	if ((currentAi.web_search === true) !== (targetAi.web_search === true)) {
		items.push({
			label: t('资料搜索'),
			before: t(currentAi.web_search ? '开启' : '关闭'),
			after: t(targetAi.web_search ? '开启' : '关闭')
		});
	}
	if (currentAi.prompt !== targetAi.prompt) {
		items.push({
			label: t('辅导提示词'),
			before: currentAi.prompt || t('无'),
			after: targetAi.prompt,
			multiline: true
		});
	}
	return items;
}
