import { WEBUI_API_BASE_URL } from '$lib/constants';
import type { ThinkingSetting, ReflectionQuestion } from './index';
import type { WritingNode } from '$lib/utils/writing-document';
import type { WritingMaterial } from '$lib/types/writing-materials';
import type { AssignmentDraft } from '$lib/utils/assignment-form';
import { toLocalDateTimeInput } from '$lib/utils/education';

export type AiCandidate = {
	prompt: string;
	model_id: string;
	thinking: ThinkingSetting;
	template_version: number;
	web_search?: boolean;
	// 追问对话可选的更快模型与思考档位；缺省时沿用主模型与主档位。
	follow_up_model_id?: string | null;
	follow_up_thinking_level?: ThinkingSetting | null;
};
export type Preparation = {
	id: string;
	revision: number;
	assignment_id: string | null;
	base_config_revision: number | null;
	payload: { assignment: ReturnType<typeof preparationAssignment>; ai: AiCandidate };
	published: { assignment_ids: string[] } | null;
	updated_at?: number;
	coverage?: { stages: string[]; unavailable?: string };
	trials?: { id: string; created_at: number; sequence: number }[];
};
export type Trial = {
	id: string;
	preparation_id: string;
	sequence: number;
	created_at?: number;
	config: { ai: AiCandidate; title: string; description: string };
	state: {
		baseline: string | null;
		baseline_json?: WritingNode | null;
		draft: string;
		draft_json?: WritingNode | null;
		material_ids?: string[];
		image_reading_enabled?: boolean;
		status: string;
		running_event_id: string | null;
		dialogue: { role: string; content: string }[];
		submission_preview?: { text: string; reflection_questions: ReflectionQuestion[] };
		evaluation?: { rating: string; notes: string };
	};
	events: {
		id: string;
		sequence: number;
		action: string;
		state: Trial['state'];
		call: Record<string, unknown> | null;
	}[];
};

export type TrialModelOption = {
	id: string;
	name: string;
	capabilities: {
		reasoning?: boolean;
		vision?: boolean;
		pdf_input?: boolean;
		[key: string]: unknown;
	};
	thinking_support: { can_turn_off?: boolean; graded?: boolean; [key: string]: unknown };
};

export type WorkbenchInput = {
	comparison_mode: 'models' | 'prompts';
	title: string;
	description: string;
	candidates: AiCandidate[];
	sample: string;
	sample_json?: WritingNode | null;
	sample_material_ids?: string[];
	image_reading_enabled?: boolean;
};

export type TeachingWorkbench = {
	id: string;
	preparation_id: string;
	seed_trial_id: string;
	revision: number;
	payload: WorkbenchInput;
};

export type TeachingComparisonGroup = {
	id: string;
	workbench_id: string;
	payload: WorkbenchInput;
	trials: Trial[];
	created_at: number;
};

export type SavedTeachingPlan = {
	id: string;
	trial_id: string;
	name: string;
	config: Trial['config'];
	created_at: number;
};

export type TrialSampleExtraction = {
	filename: string;
	text: string;
	chars: number;
};

export type TrialSampleImportResult = {
	filename: string;
	text: string;
	chars: number;
	content_json: WritingNode;
	material: WritingMaterial;
	image_count: number;
	has_native_pdf: boolean;
	has_charts: boolean;
};

export async function teachingApi<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
	const response = await fetch(`${WEBUI_API_BASE_URL}${path}`, {
		method,
		headers: { Authorization: `Bearer ${localStorage.token}`, 'Content-Type': 'application/json' },
		...(body === undefined ? {} : { body: JSON.stringify(body) })
	});
	if (!response.ok) throw { ...(await response.json()), status: response.status };
	return response.json();
}

export async function extractTrialSample(file: File): Promise<TrialSampleExtraction> {
	const formData = new FormData();
	formData.append('file', file);
	const response = await fetch(`${WEBUI_API_BASE_URL}/teacher/teaching-trials/extract-sample`, {
		method: 'POST',
		headers: { Authorization: `Bearer ${localStorage.token}` },
		body: formData
	});
	if (!response.ok) throw { ...(await response.json()), status: response.status };
	return response.json();
}

export async function importTrialSample(
	workbenchId: string,
	file: File
): Promise<TrialSampleImportResult> {
	const formData = new FormData();
	formData.append('file', file);
	const response = await fetch(
		`${WEBUI_API_BASE_URL}/teacher/teaching-workbenches/${workbenchId}/import-sample`,
		{
			method: 'POST',
			headers: { Authorization: `Bearer ${localStorage.token}` },
			body: formData
		}
	);
	if (!response.ok) throw { ...(await response.json()), status: response.status };
	return response.json();
}

export async function getTrialMaterialAsset(materialId: string, asset: string): Promise<Blob> {
	const response = await fetch(
		`${WEBUI_API_BASE_URL}/teacher/teaching-trial-materials/${materialId}/assets/${encodeURIComponent(asset)}`,
		{
			headers: { Authorization: `Bearer ${localStorage.token}` }
		}
	);
	if (!response.ok) throw { status: response.status };
	return response.blob();
}

export async function trialAction(
	id: string,
	body: unknown,
	onDelta: (text: string) => void,
	signal?: AbortSignal
): Promise<void> {
	const response = await fetch(`${WEBUI_API_BASE_URL}/teacher/teaching-trials/${id}/actions`, {
		method: 'POST',
		headers: {
			Authorization: `Bearer ${localStorage.token}`,
			'Content-Type': 'application/json',
			Accept: 'text/event-stream, application/json'
		},
		body: JSON.stringify(body),
		signal
	});
	if (!response.ok) throw await response.json();
	if (!response.headers.get('content-type')?.includes('text/event-stream')) {
		await response.json();
		return;
	}
	const reader = response.body!.getReader();
	const decoder = new TextDecoder();
	let pending = '';
	let done = false;
	while (true) {
		const chunk = await reader.read();
		if (chunk.done) break;
		pending += decoder.decode(chunk.value, { stream: true });
		const lines = pending.split('\n');
		pending = lines.pop()!;
		for (const line of lines)
			if (line.startsWith('data:')) {
				const data = JSON.parse(line.slice(5));
				if (data.delta) onDelta(data.delta);
				if (data.done) done = true;
			}
	}
	if (!done) throw new Error('Generation interrupted. Your trial history has been retained.');
}

export function preparationAssignment(draft: AssignmentDraft, classrooms: string[]) {
	return {
		draft_min_chars: draft.taskMode === 'from_scratch' ? 0 : (draft.draftMinChars ?? 0),
		photo_transcription_enabled: draft.photoTranscriptionEnabled,
		image_reading_enabled: draft.imageReadingEnabled,
		title: draft.title,
		description: draft.description,
		classroom_ids: classrooms,
		due_at: draft.dueAt ? Math.floor(new Date(draft.dueAt).getTime() / 1000) : null,
		score_max: draft.scoreMax,
		coaching_style: draft.coachingStyle,
		task_mode: draft.taskMode,
		scoring_mode: draft.scoringMode,
		challenge_enabled: draft.challengeEnabled,
		challenge_rounds: draft.challengeRounds,
		challenge_focus_keys: [...draft.challengeFocusKeys],
		reflection_questions: draft.reflectionQuestions.map((q) => ({ ...q, options: [...q.options] })),
		rubric_schema: {
			criteria: draft.rubricCriteria.map((c) => ({
				key: c.key,
				label: c.label,
				max_score: c.maxScore
			}))
		},
		model_params: {
			thinking: draft.thinking,
			students_choose_thinking: draft.studentsChooseThinking
		}
	};
}

export function assignmentFromPreparation(
	a: Preparation['payload']['assignment']
): AssignmentDraft {
	return {
		draftMinChars: a.draft_min_chars || undefined,
		photoTranscriptionEnabled: a.photo_transcription_enabled,
		imageReadingEnabled: a.image_reading_enabled,
		title: a.title,
		description: a.description ?? '',
		dueAt: a.due_at ? toLocalDateTimeInput(a.due_at) : '',
		scoreMax: String(a.score_max),
		scoringMode: a.scoring_mode,
		taskMode: a.task_mode,
		coachingStyle: a.coaching_style,
		challengeEnabled: a.challenge_enabled,
		challengeRounds: a.challenge_rounds,
		challengeFocusKeys: [...a.challenge_focus_keys],
		reflectionQuestions: structuredClone(a.reflection_questions),
		rubricCriteria: a.rubric_schema.criteria.map((c) => ({
			key: c.key,
			label: c.label,
			maxScore: String(c.max_score)
		})),
		thinking: a.model_params.thinking,
		studentsChooseThinking: a.model_params.students_choose_thinking
	};
}
