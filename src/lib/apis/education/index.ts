import type { ProviderQuirk } from '$lib/utils/provider-quirks';
import { WEBUI_API_BASE_URL, WEBUI_BUILD_HASH } from '$lib/constants';
import type {
	DiscussionLedgerItem,
	DiscussionLedgerStatus,
	EditorOperationType,
	ReflectionAnswer,
	ReflectionQuestion,
	ReflectionQuestionSet,
	StudentGrowthGoal,
	StudentProfile,
	StudentProfileFilters,
	TeacherStudentNote,
	TeacherStudentProfile,
	WritingSourceType,
	WritingVersionTrigger
} from './types';
import { buildProfileQuery } from '$lib/utils/growth-profile';

export type * from './types';

export const getWritingProcessSummary = async (
	token: string,
	sessionId: string
): Promise<{ clarification_answered_count: number }> => {
	return fetch(`${WEBUI_API_BASE_URL}/writing/${sessionId}/process-summary`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

const parseErrorResponse = async (res: Response) => {
	const contentType = res.headers.get('content-type') || '';
	const retryAfter = res.headers.get('retry-after');
	const metadata = {
		status: res.status,
		requestId: res.headers.get('x-request-id') ?? undefined,
		code: res.headers.get('x-writing-error-code') ?? undefined,
		field: res.headers.get('x-writing-error-field') ?? undefined,
		retryAfterMs: retryAfter
			? Math.max(
					0,
					/^\d+$/.test(retryAfter) ? Number(retryAfter) * 1000 : Date.parse(retryAfter) - Date.now()
				)
			: undefined
	};
	if (contentType.includes('application/json')) {
		try {
			return { ...(await res.clone().json()), ...metadata };
		} catch {}
	}

	const text = await res.text();
	return {
		detail: text || res.statusText || 'Request failed',
		...metadata
	};
};

const handleJson = async (res: Response) => {
	if (!res.ok) {
		throw await parseErrorResponse(res);
	}
	return res.json();
};

const withAuth = (token: string) => ({
	Accept: 'application/json',
	'Content-Type': 'application/json',
	authorization: `Bearer ${token}`
});

const writingSaveRequest = async (url: string, options: RequestInit) => {
	const controller = new AbortController();
	const timer = setTimeout(() => controller.abort(), 20000);
	const headers = new Headers(options.headers);
	headers.set('X-Writing-Client-Build', WEBUI_BUILD_HASH);
	try {
		return await fetch(url, { ...options, headers, signal: controller.signal }).then(handleJson);
	} finally {
		clearTimeout(timer);
	}
};

export const getMyClassroom = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/classroom`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const createClassroom = async (
	token: string,
	payload: {
		name: string;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/classrooms`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const joinClassroom = async (
	token: string,
	payload: {
		invite_code: string;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/classrooms/join`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const regenerateClassroomInviteCode = async (token: string, classroomId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/classrooms/${classroomId}/invite-code/regenerate`, {
		method: 'POST',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherClassrooms = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherOverview = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/overview`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherAssignments = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherReview = async (
	token: string,
	params: {
		review_status?: string;
		classroom_id?: string;
		assignment_id?: string;
		sort?: string;
		only_suspected?: boolean;
		only_bursts?: boolean;
		limit?: number;
		offset?: number;
	} = {}
) => {
	const query = new URLSearchParams();
	for (const [key, value] of Object.entries(params)) {
		if (value !== undefined && value !== null && `${value}` !== '') {
			query.set(key, `${value}`);
		}
	}
	const suffix = query.toString() ? `?${query.toString()}` : '';
	return fetch(`${WEBUI_API_BASE_URL}/teacher/review${suffix}`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherClassroom = async (token: string, classroomId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getClassroomMembers = async (token: string, classroomId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/members`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const addClassroomMember = async (
	token: string,
	classroomId: string,
	payload: { user_id: string; member_role?: string }
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/members`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const removeClassroomMember = async (
	token: string,
	classroomId: string,
	memberUserId: string
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/members/${memberUserId}`, {
		method: 'DELETE',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherClassroomAssignments = async (token: string, classroomId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/assignments`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export type CoachingStyle = 'socratic' | 'balanced' | 'hands_off';
/** 作业形式:从零写作 / 修订初稿(学生先交课外写好的初稿,再和 AI 对话修改)。 */
export type TaskMode = 'from_scratch' | 'revise_argument';

/** 思考档位:model_default 不发档位,按模型自己的设定(含管理员保存在模型上的档位)。 */
export type ThinkingSetting = 'model_default' | 'off' | 'low' | 'medium' | 'high';
/** 辅导对话的思考档位由谁定:管理员 / 教师按作业 / 教师按作业并可交给学生开关。 */
export type ThinkingControl = 'admin' | 'teacher' | 'student';
export type AiStepKey =
	| 'coaching_chat'
	| 'first_read'
	| 'revision_review'
	| 'whole_review'
	| 'reader_check'
	| 'photo_transcription'
	| 'image_parsing'
	| 'class_insight';
/** 管理员没给这一步指定模型时用谁的;admin_model 表示必须指定(图片识别)。 */
export type AiStepModelSource = 'student_chat_model' | 'teacher_chat_model' | 'admin_model';
/** 后端 services/education/ai_steps.py 的登记,管理员表与教师卡都按它生成。 */
export type AiStep = {
	key: AiStepKey;
	model_source: AiStepModelSource;
	model_configurable: boolean;
	teacher_controllable: boolean;
};
/** 教师按作业设的辅导对话参数;thinking 为 null 沿用管理员默认。 */
export type AssignmentModelParams = {
	thinking: ThinkingSetting | null;
	students_choose_thinking: boolean;
};
/** 一次辅导对话实际用的思考档位与来源(admin 管理员默认 / teacher 作业设定 / student 学生关掉)。 */
export type CoachingThinking = {
	control: ThinkingControl;
	level: ThinkingSetting;
	source: 'admin' | 'teacher' | 'student';
	students_choose: boolean;
};
/**
 * 管理员表与教师卡的一行。model_id 是管理员为这一步指定的模型(没指定为 null);
 * model_available 为 false 时它已被删掉,这一步回落到 model_source(图片识别则不可用)。
 */
export type AiStepView = {
	key: AiStepKey;
	model_source: AiStepModelSource;
	model_id: string | null;
	model_name: string | null;
	model_available: boolean;
	control: ThinkingControl;
	thinking: ThinkingSetting;
	/** 所选模型的思考格式(服务商),与所选模型和档位要提醒管理员的事(后端 utils/provider_quirks.py)。 */
	thinking_format: string | null;
	quirks: ProviderQuirk[];
};
/** 平台步骤的设置:model 为 null 时按 model_source(图片识别为 null 即不提供图片导入)。 */
export type PlatformStepPolicy = { model: string | null; thinking: ThinkingSetting };
/** 服务商一时出错时自动重发的一处;admin_toggle 为假的始终重发(后端 ai_steps.py 的 RETRY_SCOPES)。 */
export type RetryScope = {
	key: 'assignment_chat' | 'platform_steps' | 'personal_writing';
	admin_toggle: boolean;
};
/** 管理员能开关的那几处,各一项。 */
export type AutoRetryPolicy = { personal_writing: boolean };
export type AiStepPolicy = {
	coaching_chat: { control: ThinkingControl; default: ThinkingSetting };
	revision_review: PlatformStepPolicy;
	whole_review: PlatformStepPolicy;
	first_read: PlatformStepPolicy;
	reader_check: PlatformStepPolicy;
	photo_transcription: PlatformStepPolicy;
	image_parsing: PlatformStepPolicy;
	class_insight: PlatformStepPolicy;
};

export const createAssignment = async (
	token: string,
	payload: {
		draft_min_chars?: number;
		photo_transcription_enabled?: boolean;
		image_reading_enabled?: boolean;
		title: string;
		description?: string;
		classroom_ids: string[];
		due_at: number;
		score_max: number;
		coaching_style: CoachingStyle;
		task_mode?: TaskMode;
		scoring_mode?: ScoringMode;
		challenge_enabled?: boolean;
		challenge_rounds?: number;
		challenge_focus_keys?: string[];
		reflection_questions: ReflectionQuestion[];
		rubric_schema: {
			criteria: Array<{ key: string; label: string; max_score: number }>;
		};
		model_params?: AssignmentModelParams;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

/** 教师以往作业里用过的反思题，新的在前，内容相同的只留最近一份。 */
export const getTeacherReflectionQuestionSets = async (
	token: string
): Promise<ReflectionQuestionSet[]> => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/reflection-question-sets`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export type ImageParsingModelView = { id: string; name: string; available: boolean };

export const getTeacherAssignmentDefaults = async (
	token: string
): Promise<{
	coaching_style: CoachingStyle;
	task_mode: TaskMode | null;
	allowed_task_modes: TaskMode[];
	teaching_configs: Record<TaskMode, TeachingConfig>;
	photo_transcription_model: ImageParsingModelView | null;
	image_parsing_model: ImageParsingModelView | null;
	rubrics: Record<TaskMode, Array<{ label: string; max_score: number }>>;
	thinking: { control: ThinkingControl; default: ThinkingSetting };
}> => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignment-defaults`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

/** 作业页「AI 设置」卡:各步骤此刻对本作业生效的思考档位与来源。 */
export const getTeacherAssignmentAiSettings = async (
	token: string,
	assignmentId: string
): Promise<{
	steps: AiStepView[];
	coaching_thinking: CoachingThinking;
	fixed_by_assignment?: boolean;
}> => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/ai-settings`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherAssignment = async (token: string, assignmentId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const deleteAssignment = async (token: string, assignmentId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}`, {
		method: 'DELETE',
		headers: withAuth(token)
	}).then(handleJson);
};

export const setAssignmentVisibility = async (
	token: string,
	assignmentId: string,
	hidden: boolean
) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/visibility`, {
		method: 'PATCH',
		headers: withAuth(token),
		body: JSON.stringify({ hidden })
	}).then(handleJson);
};

export const getAssignmentUnsubmittedStudents = async (token: string, assignmentId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/unsubmitted`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const grantAssignmentExtension = async (
	token: string,
	assignmentId: string,
	studentUserId: string,
	payload: { due_at: number; reason?: string | null }
) => {
	return fetch(
		`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/extensions/${studentUserId}`,
		{
			method: 'PUT',
			headers: withAuth(token),
			body: JSON.stringify(payload)
		}
	).then(handleJson);
};

export const revokeAssignmentExtension = async (
	token: string,
	assignmentId: string,
	studentUserId: string
) => {
	return fetch(
		`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/extensions/${studentUserId}`,
		{
			method: 'DELETE',
			headers: withAuth(token)
		}
	).then(handleJson);
};

export const remindUnsubmittedStudents = async (
	token: string,
	assignmentId: string,
	payload: { user_ids?: string[] } = {}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/remind`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const updateAssignment = async (
	token: string,
	assignmentId: string,
	payload: {
		expected_config_revision: number;
		change_summary: string;
		adopt_latest_teaching_config?: boolean;
		draft_min_chars?: number;
		photo_transcription_enabled?: boolean;
		image_reading_enabled?: boolean;
		title?: string;
		description?: string;
		classroom_id?: string;
		status?: string;
		due_at?: number;
		score_max?: number;
		coaching_style?: CoachingStyle;
		task_mode?: TaskMode;
		scoring_mode?: ScoringMode;
		challenge_enabled?: boolean;
		challenge_rounds?: number;
		challenge_focus_keys?: string[];
		reflection_questions?: ReflectionQuestion[];
		rubric_schema?: {
			criteria: Array<{ key: string; label: string; max_score: number }>;
		};
		model_params?: AssignmentModelParams;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}`, {
		method: 'PATCH',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const getAssignmentWorkspace = async (token: string, assignmentId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/workspace`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getWritingHome = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/home`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const createPersonalWriting = async (
	token: string,
	payload: {
		title?: string;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/personal`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const getWritingWorkspace = async (token: string, sessionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/writing/${sessionId}/workspace`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const deletePersonalWriting = async (token: string, sessionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/personal/${sessionId}`, {
		method: 'DELETE',
		headers: withAuth(token)
	}).then(handleJson);
};

export const autosaveWritingSession = async (
	token: string,
	sessionId: string,
	payload: {
		content_json: object | null;
		content_html?: string;
		content_text: string;
		save_reason?: string;
	}
) => {
	return writingSaveRequest(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/autosave`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	});
};

export const createWritingVersion = async (
	token: string,
	sessionId: string,
	payload: {
		trigger_type: WritingVersionTrigger;
		content_json: object | null;
		content_text: string;
	}
) => {
	return writingSaveRequest(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/versions`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	});
};

export const createProvenanceSegments = async (
	token: string,
	sessionId: string,
	payload: {
		version_id?: string | null;
		segments: Array<{
			segment_id: string;
			source_type: WritingSourceType;
			segment_text: string;
			source_message_id?: string | null;
			start_offset?: number | null;
			end_offset?: number | null;
			metadata_json?: Record<string, unknown> | null;
		}>;
		replace_existing?: boolean;
	}
) => {
	return writingSaveRequest(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/provenance`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	});
};

/** 修订初稿作业:冻结课外写好的初稿为修改起点,成功后返回更新过的写作会话。 */
export const submitDraftBaseline = async (
	token: string,
	sessionId: string,
	text: string,
	materials: import('$lib/types/writing-materials').MaterialSelection[] = [],
	contentJson?: import('$lib/utils/writing-document').WritingNode,
	expectedDraftRevision?: number
) => {
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/draft-baseline`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify({
			text,
			materials,
			content_json: contentJson,
			expected_draft_revision: expectedDraftRevision
		})
	}).then(handleJson);
};

/** 撤回初稿重新开始:连同正文、写作过程和本作业的对话一起删掉,仅限从没提交过。 */
export const resetDraftBaseline = async (token: string, sessionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/draft-baseline`, {
		method: 'DELETE',
		headers: withAuth(token)
	}).then(handleJson);
};

export type RevisionDecision = 'revised' | 'partly' | 'kept';

// 第一次通读给每个评分维度的结论:要改(提交时必须交代)、可改进(可以交代)、达标、暂缓。
export type RevisionStatus = 'problem' | 'minor' | 'ok' | 'deferred';

// 导入原文件与材料读取报告；学生确认初稿或插入编辑器时才激活随附材料。
export const extractImportDocument = async (token: string, sessionId: string, file: File) => {
	const body = new FormData();
	body.append('file', file);
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/import/document`, {
		method: 'POST',
		headers: { Accept: 'application/json', authorization: `Bearer ${token}` },
		body
	}).then(handleJson) as Promise<{
		text: string;
		content_json: import('$lib/utils/writing-document').WritingNode;
		material: import('$lib/types/writing-materials').WritingMaterial;
	}>;
};

export const getWritingMaterials = async (token: string, sessionId: string) =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/materials`, {
		headers: withAuth(token)
	}).then(handleJson) as Promise<import('$lib/types/writing-materials').WritingMaterial[]>;

export const attachWritingMaterials = async (
	token: string,
	sessionId: string,
	materials: import('$lib/types/writing-materials').MaterialSelection[],
	replace: boolean
) =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/materials`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify({ materials, replace })
	}).then(handleJson);

export const getWritingMaterialAsset = async (
	token: string,
	materialId: string,
	asset: string,
	submissionId?: string | null
) => {
	const query = submissionId ? `?submission_id=${encodeURIComponent(submissionId)}` : '';
	const response = await fetch(
		`${WEBUI_API_BASE_URL}/writing-materials/${encodeURIComponent(materialId)}/assets/${encodeURIComponent(asset)}${query}`,
		{ headers: withAuth(token) }
	);
	if (!response.ok) await handleJson(response);
	return response.blob();
};

// 上传用途由学生明确选择：照片转录返回正文；参考图返回图像节点。两种方式均保留原件。
export type ImageUploadPurpose = 'photo_to_text' | 'reference';
export const extractImportImages = async (
	token: string,
	sessionId: string,
	files: File[],
	purpose: ImageUploadPurpose
) => {
	const body = new FormData();
	body.append('purpose', purpose);
	for (const file of files) body.append('files', file);
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/import/images`, {
		method: 'POST',
		headers: { Accept: 'application/json', authorization: `Bearer ${token}` },
		body
	}).then(handleJson) as Promise<{
		text: string;
		content_json: import('$lib/utils/writing-document').WritingNode;
		materials: import('$lib/types/writing-materials').WritingMaterial[];
	}>;
};

export const getPendingWritingDraft = (token: string, sessionId: string) =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/pending-draft`, {
		headers: withAuth(token)
	}).then(handleJson);

export const savePendingWritingDraft = (
	token: string,
	sessionId: string,
	payload: {
		content_json: import('$lib/utils/writing-document').WritingNode;
		materials: import('$lib/types/writing-materials').MaterialSelection[];
		expected_revision: number;
	}
) =>
	writingSaveRequest(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/pending-draft`, {
		method: 'PUT',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	});

export const readWritingImage = (
	token: string,
	sessionId: string,
	materialId: string,
	blockId: string
) =>
	fetch(
		`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/materials/${materialId}/read?block_id=${encodeURIComponent(blockId)}`,
		{
			method: 'POST',
			headers: withAuth(token)
		}
	).then(handleJson);

export const downloadWritingWord = async (
	token: string,
	options: {
		sessionId?: string;
		submissionId?: string;
		versionId?: string;
		contentJson?: import('$lib/utils/writing-document').WritingNode;
		pending?: boolean;
	}
) => {
	const path = options.submissionId
		? `/submissions/${options.submissionId}/export/word${options.versionId ? '?expected_version_id=' + encodeURIComponent(options.versionId) : ''}`
		: `/writing-sessions/${options.sessionId}/export/word`;
	const response = await fetch(`${WEBUI_API_BASE_URL}${path}`, {
		method: options.submissionId ? 'GET' : 'POST',
		headers: withAuth(token),
		...(options.submissionId
			? {}
			: {
					body: JSON.stringify({
						content_json: options.contentJson,
						pending: options.pending ?? false
					})
				})
	});
	if (!response.ok) await handleJson(response);
	const match = response.headers.get('Content-Disposition')?.match(/filename\*=UTF-8''([^;]+)/i);
	const filename = match ? decodeURIComponent(match[1]) : '稿件.docx';
	const url = URL.createObjectURL(await response.blob());
	const anchor = document.createElement('a');
	anchor.href = url;
	anchor.download = filename;
	anchor.click();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
};

export const createEditorOperations = async (
	token: string,
	sessionId: string,
	payload: {
		operations: Array<{
			op_type: EditorOperationType;
			source_type: WritingSourceType;
			start_offset?: number | null;
			end_offset?: number | null;
			inserted_text?: string | null;
			deleted_text?: string | null;
			batch_id: string;
			occurred_at_ms: number;
			client_sequence: number;
			metadata_json?: Record<string, unknown> | null;
		}>;
	}
) => {
	return writingSaveRequest(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/operations`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	});
};

export const setWritingSessionActiveChat = async (
	token: string,
	sessionId: string,
	chatId: string | null
) => {
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/active-chat`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify({
			chat_id: chatId
		})
	}).then(handleJson);
};

export const upsertWritingChatMessage = async (
	token: string,
	sessionId: string,
	messageId: string,
	payload: {
		message: Record<string, unknown>;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/chat/messages/${messageId}`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const submitAssignment = async (
	token: string,
	assignmentId: string,
	payload: {
		writing_session_id: string;
		expected_config_revision: number;
		final_content_json: object | null;
		final_content_html?: string;
		final_content_text: string;
		ai_used: boolean;
		// 仅当存在可证的平台侧初读失败时才被服务端接受；单方面为真不会放行。
		allow_without_first_read?: boolean;
		reflection_answers: ReflectionAnswer[];
		data_completeness: {
			version_data_complete: boolean;
			editor_operations_complete: boolean;
			source_tracking_complete: boolean;
		};
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/submit`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export type ConversationSection = {
	id: string;
	index: number;
	after_message_id: string | null;
	created_at: number;
};

export const createConversationSection = async (
	token: string,
	sessionId: string
): Promise<{ section: ConversationSection; sections: ConversationSection[] }> => {
	return fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/conversation-sections`, {
		method: 'POST',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getDiscussionLedger = (
	token: string,
	sessionId: string
): Promise<{ discussion_ledger: DiscussionLedgerItem[] }> =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/discussion-ledger`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);

export const createDiscussionLedgerItem = (
	token: string,
	sessionId: string,
	payload: { summary: string; note?: string; source?: string }
): Promise<{ discussion_ledger: DiscussionLedgerItem[] }> =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/discussion-ledger`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);

export const updateDiscussionLedgerItem = (
	token: string,
	sessionId: string,
	itemId: string,
	payload: { status?: DiscussionLedgerStatus; note?: string }
): Promise<{ discussion_ledger: DiscussionLedgerItem[] }> =>
	fetch(
		`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/discussion-ledger/${encodeURIComponent(itemId)}`,
		{
			method: 'PATCH',
			headers: withAuth(token),
			body: JSON.stringify(payload)
		}
	).then(handleJson);

export const deleteDiscussionLedgerItem = (
	token: string,
	sessionId: string,
	itemId: string
): Promise<{ discussion_ledger: DiscussionLedgerItem[] }> =>
	fetch(
		`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/discussion-ledger/${encodeURIComponent(itemId)}`,
		{
			method: 'DELETE',
			headers: withAuth(token)
		}
	).then(handleJson);

export const getMyAssignmentSubmissions = async (token: string, assignmentId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/me/submissions`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getSubmissionReview = async (token: string, submissionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/review`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const saveSubmissionReview = async (
	token: string,
	submissionId: string,
	payload: {
		expected_final_version_id: string;
		expected_review_revision: number;
		expected_scoring_config: {
			scoring_mode: 'dimensions' | 'total';
			score_max: number;
			rubric_schema: { criteria: Array<{ key: string; label: string; max_score: number }> };
		};
		review_status: string;
		score?: number | null;
		/** 教师给反思打的 1—5 分；标为「已批改」时必填。 */
		reflection_score?: number | null;
		/** 教师给提问打的 1—5 分；本轮有 AI 对话且标为「已批改」时必填，没有对话时不能给。 */
		prompt_score?: number | null;
		overall_comment?: string;
		rubric_scores?: Record<string, number> | null;
		returned_comment?: string;
		resubmit_due_at?: number | null;
		/** 让质疑读者下一轮就着这条退回意见追问。只在退回时有意义。 */
		challenge_followup?: boolean;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/review`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const getSubmissionVersions = async (token: string, submissionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/versions`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const recomputeSubmissionAnalysis = async (token: string, submissionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/analysis`, {
		method: 'POST',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getSubmissionRoundDiff = async (token: string, submissionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/diff`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

/** 修订初稿作业:初稿 → 本轮终稿的对比块;不是修订初稿作业时 has_baseline 为 false。 */
export const getSubmissionDraftDiff = async (token: string, submissionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/draft-diff`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherSubmissionDetail = async (token: string, submissionId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getTeacherDashboard = async (token: string, assignmentId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/dashboard`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getSubmissionAnalysisSegmentDetail = async (
	token: string,
	submissionId: string,
	segmentId: string
) => {
	return fetch(
		`${WEBUI_API_BASE_URL}/teacher/submissions/${submissionId}/analysis/segments/${segmentId}`,
		{
			method: 'GET',
			headers: withAuth(token)
		}
	).then(handleJson);
};

export const getClassroomProgress = async (token: string, classroomId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/progress`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const bulkImportClassroomMembers = async (
	token: string,
	classroomId: string,
	payload: {
		user_ids?: string[];
		emails?: string[];
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/bulk-import`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const getStudentProfile = async (
	token: string,
	classroomId: string,
	studentUserId: string,
	filters: StudentProfileFilters = {}
): Promise<TeacherStudentProfile> => {
	const query = buildProfileQuery(filters);
	const suffix = query ? `?${query}` : '';
	return fetch(
		`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/students/${studentUserId}/profile${suffix}`,
		{
			method: 'GET',
			headers: withAuth(token)
		}
	).then(handleJson);
};

export const bulkRemoveClassroomMembers = async (
	token: string,
	classroomId: string,
	payload: { user_ids: string[] }
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/members/bulk-remove`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const transferClassroomMembers = async (
	token: string,
	classroomId: string,
	payload: { user_ids: string[]; target_classroom_id: string }
) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/members/transfer`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const exportClassroomProgress = async (token: string, classroomId: string) => {
	const res = await fetch(`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/export`, {
		method: 'GET',
		headers: {
			Accept: 'text/csv',
			authorization: `Bearer ${token}`
		}
	});
	if (!res.ok) {
		throw await parseErrorResponse(res);
	}
	return res.text();
};

export type ResearchExportFilters = {
	classroom_id?: string;
	start_at?: number;
	end_at?: number;
	include_text?: boolean;
};

// 教研导出返回的是 zip（README + 三张 CSV），不是 CSV 文本，所以取 blob。
export const exportResearchDataset = async (
	token: string,
	filters: ResearchExportFilters = {}
): Promise<{ blob: Blob; filename: string }> => {
	const params = new URLSearchParams();
	if (filters.classroom_id) params.set('classroom_id', filters.classroom_id);
	if (filters.start_at != null) params.set('start_at', String(filters.start_at));
	if (filters.end_at != null) params.set('end_at', String(filters.end_at));
	if (filters.include_text) params.set('include_text', 'true');
	const query = params.toString();
	const res = await fetch(`${WEBUI_API_BASE_URL}/research/export${query ? `?${query}` : ''}`, {
		method: 'GET',
		headers: {
			Accept: 'application/zip',
			authorization: `Bearer ${token}`
		}
	});
	if (!res.ok) {
		throw await parseErrorResponse(res);
	}
	const disposition = res.headers.get('Content-Disposition') ?? '';
	const matched = disposition.match(/filename="([^"]+)"/);
	return {
		blob: await res.blob(),
		filename: matched?.[1] ?? 'research-export.zip'
	};
};

export const getMyWritingProfile = async (
	token: string,
	filters: StudentProfileFilters = {}
): Promise<StudentProfile> => {
	const query = buildProfileQuery(filters);
	const suffix = query ? `?${query}` : '';
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/profile${suffix}`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const createGrowthGoal = async (
	token: string,
	payload: {
		goal_text: string;
		classroom_id?: string;
		assignment_id?: string;
		target_at?: number;
	}
): Promise<StudentGrowthGoal> => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/goals`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const updateGrowthGoal = async (
	token: string,
	goalId: string,
	payload: {
		goal_text?: string;
		target_at?: number | null;
		status?: 'active' | 'completed' | 'archived';
	}
): Promise<StudentGrowthGoal> => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/goals/${goalId}`, {
		method: 'PATCH',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const createTeacherStudentNote = async (
	token: string,
	classroomId: string,
	studentUserId: string,
	payload: { content: string; observed_at?: number }
): Promise<TeacherStudentNote> => {
	return fetch(
		`${WEBUI_API_BASE_URL}/teacher/classrooms/${classroomId}/students/${studentUserId}/profile-notes`,
		{
			method: 'POST',
			headers: withAuth(token),
			body: JSON.stringify(payload)
		}
	).then(handleJson);
};

export const updateTeacherStudentNote = async (
	token: string,
	noteId: string,
	payload: { content?: string; observed_at?: number }
): Promise<TeacherStudentNote> => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/profile-notes/${noteId}`, {
		method: 'PATCH',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const deleteTeacherStudentNote = async (token: string, noteId: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/profile-notes/${noteId}`, {
		method: 'DELETE',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getStudentAssignments = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/assignments`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getStudentAssignmentWorkspaces = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/writing/workspaces`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const getEducationNotificationSummary = async (token: string) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/notifications/summary`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const markEducationNotificationsRead = async (
	token: string,
	payload: {
		types?: string[];
		assignment_id?: string;
	}
) => {
	return fetch(`${WEBUI_API_BASE_URL}/me/notifications/mark-read`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

// --- 提交前质疑环节 -------------------------------------------------------
// 质疑读者与左侧辅导助手是两个相反的角色：辅导助手负责帮，质疑读者只负责问，
// 且它的输出进不了正文。所以这套接口独立于聊天，不复用 chat 的任何通道。

export type ChallengeStatus = 'in_progress' | 'completed' | 'skipped';

export type ChallengeTurn = {
	id: string;
	challenge_session_id: string;
	turn_no: number;
	focus_key: string;
	challenge_text: string;
	/** 这一轮质疑引用的原文片段，是修订判定与正文定位的锚点。 */
	quoted_span: string;
	response_text: string | null;
	responded_at: number | null;
	created_at: number;
};

/**
 * 一条仍不成立的点。
 *
 * focus_key 由服务端按轮次映射得出，是班级层面按维度聚合的依据。归属不上时为 null，
 * 那种条目照样展示给学生，只是不进统计表。
 */
export type ChallengeClosingItem = {
	text: string;
	turn_no: number | null;
	focus_key: string | null;
};

export type ChallengeClosing = {
	stood: string[];
	unresolved: ChallengeClosingItem[];
};

export type ChallengeSession = {
	id: string;
	writing_session_id: string;
	assignment_id: string;
	student_id: string;
	submission_round_no: number;
	/** 契约页未开始就跳过时为空：那种情况下不存在「被质疑的那一稿」。 */
	source_version_id: string | null;
	focus_keys: string[];
	planned_rounds: number;
	status: ChallengeStatus;
	closing_summary_json: ChallengeClosing | null;
	checklist_state_json: { checked_indexes: number[] } | null;
	started_at: number;
	ended_at: number | null;
};

/** 一轮质疑对应的那处正文，在最终交上来的稿子里变了没有。 */
export type ChallengeRevisionTurn = {
	turn_no: number;
	focus_key: string;
	quoted_span: string;
	changed: boolean;
	/** 这句在最终稿里的样子；被整段删掉时为 null。 */
	final_span: string | null;
};

export type ChallengeRevision = {
	revised: boolean;
	changed_spans: number;
	total_spans: number;
	turns: ChallengeRevisionTurn[];
};

export type ChallengeDetail = {
	session: ChallengeSession;
	turns: ChallengeTurn[];
	/** 只有教师读提交时才带，提交那一刻就冻好了。 */
	revision?: ChallengeRevision | null;
};

export const startAssignmentChallenge = async (
	token: string,
	assignmentId: string,
	payload: { writing_session_id: string; model: string }
): Promise<ChallengeDetail> => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/challenge/start`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const getCurrentAssignmentChallenge = async (
	token: string,
	assignmentId: string,
	writingSessionId: string
): Promise<ChallengeDetail | null> => {
	const query = new URLSearchParams({ writing_session_id: writingSessionId });
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/challenge/current?${query}`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export const respondToChallenge = async (
	token: string,
	challengeSessionId: string,
	payload: { turn_no: number; response_text: string; model: string }
): Promise<ChallengeDetail> => {
	return fetch(`${WEBUI_API_BASE_URL}/challenge/${challengeSessionId}/respond`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify(payload)
	}).then(handleJson);
};

export const skipAssignmentChallenge = async (
	token: string,
	challengeSessionId: string
): Promise<ChallengeDetail> => {
	return fetch(`${WEBUI_API_BASE_URL}/challenge/${challengeSessionId}/skip`, {
		method: 'POST',
		headers: withAuth(token)
	}).then(handleJson);
};

/**
 * 契约页尚未开始就跳过。
 *
 * 没有 session 可标记，所以按作业 + 写作会话落一条 skipped。不落的话，连开都不开
 * 的那批学生在质疑维度上完全空白，而那恰恰是最该被教师看到的信号。
 */
export const skipAssignmentChallengeBeforeStart = async (
	token: string,
	assignmentId: string,
	writingSessionId: string
): Promise<ChallengeDetail> => {
	return fetch(`${WEBUI_API_BASE_URL}/assignments/${assignmentId}/challenge/skip`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify({ writing_session_id: writingSessionId })
	}).then(handleJson);
};

export const updateChallengeChecklist = async (
	token: string,
	challengeSessionId: string,
	checkedIndexes: number[]
): Promise<ChallengeDetail> => {
	return fetch(`${WEBUI_API_BASE_URL}/challenge/${challengeSessionId}/checklist`, {
		method: 'PATCH',
		headers: withAuth(token),
		body: JSON.stringify({ checked_indexes: checkedIndexes })
	}).then(handleJson);
};

/** 一类「本班普遍站不住的论证」。只报频次，不对班级下评价性结论。 */
export type ChallengeInsightCategory = {
	name: string;
	hits: number;
	samples: string[];
	advice: string;
};

export type ChallengeInsight = {
	categories: ChallengeInsightCategory[];
	sample_size: number;
	below_threshold: boolean;
	threshold: number;
	generated_at: number | null;
};

/**
 * 生成班级教研分析。
 *
 * 由教师主动触发，不随看板自动加载——这是唯一一处会调模型的班级分析。服务端按输入
 * 哈希缓存，内容没变不会重算。
 */
export const generateChallengeInsight = async (
	token: string,
	assignmentId: string,
	model: string
): Promise<ChallengeInsight> => {
	return fetch(`${WEBUI_API_BASE_URL}/teacher/assignments/${assignmentId}/challenge-insight`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify({ model })
	}).then(handleJson);
};

export const getSubmissionChallenge = async (
	token: string,
	submissionId: string
): Promise<ChallengeDetail | null> => {
	return fetch(`${WEBUI_API_BASE_URL}/submissions/${submissionId}/challenge`, {
		method: 'GET',
		headers: withAuth(token)
	}).then(handleJson);
};

export type ScoringMode = 'dimensions' | 'total';
export type TeachingConfig = {
	task_mode: TaskMode;
	version: number;
	created_at: number;
	prompt: string;
	default_description: string;
	scoring_mode: ScoringMode;
	score_max: number;
	rubric_schema: { criteria: Array<{ key: string; label: string; max_score: number }> };
	reflection_questions: ReflectionQuestion[];
};
export type TeacherTaskAccess = {
	allowed_task_modes: TaskMode[];
	default_task_mode: TaskMode | null;
};
export const getTeacherTaskAccess = (token: string, userId: string): Promise<TeacherTaskAccess> =>
	fetch(`${WEBUI_API_BASE_URL}/users/${userId}/assignment-types`, {
		headers: withAuth(token)
	}).then(handleJson);
export const getTeachingConfigs = (token: string): Promise<Record<TaskMode, TeachingConfig>> =>
	fetch(`${WEBUI_API_BASE_URL}/configs/education/types`, { headers: withAuth(token) }).then(
		handleJson
	);
export const saveTeachingConfig = (
	token: string,
	config: TeachingConfig
): Promise<TeachingConfig> => {
	const { task_mode, version, created_at, ...payload } = config;
	return fetch(`${WEBUI_API_BASE_URL}/configs/education/types/${task_mode}`, {
		method: 'PUT',
		headers: withAuth(token),
		body: JSON.stringify({ ...payload, expected_version: version })
	}).then(handleJson);
};
export type ReadingPurpose = 'first_read' | 'revision_review' | 'whole_review';
export type RevisionReading = {
	id: string;
	sequence_no: number;
	purpose: ReadingPurpose;
	source_text: string;
	source_version_id: string | null;
	source_hash: string;
	status: 'running' | 'ready' | 'failed';
	created_at: number;
	completed_at: number | null;
	model_id: string | null;
	thinking: string | null;
	context: {
		retrying?: boolean;
		chat_id?: string;
		message_id?: string;
		teaching_version: number;
		description_version: number;
		title: string;
		description: string | null;
	};
	feedback: {
		understanding: string;
		strength: { quote: string; feedback: string } | null;
		focus: Array<{ quote: string; feedback: string }>;
		overview: string;
	} | null;
};
export const getRevisionReadings = (token: string, sessionId: string): Promise<RevisionReading[]> =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/readings`, {
		headers: withAuth(token)
	}).then(handleJson);
export const requestRevisionReading = (
	token: string,
	sessionId: string,
	purpose: ReadingPurpose,
	modelId?: string,
	// force：学生点「重新读取」时显式重读，允许服务端跳过陈旧 running 记录的复用窗口重新认领。
	options?: { force?: boolean }
): Promise<RevisionReading> =>
	fetch(`${WEBUI_API_BASE_URL}/writing-sessions/${sessionId}/readings`, {
		method: 'POST',
		headers: withAuth(token),
		body: JSON.stringify({ purpose, model_id: modelId, force: options?.force === true })
	}).then(handleJson);

export type ProcessSnapshot = {
	id: string;
	kind: 'initial' | 'empty_start' | 'round_start' | 'version' | 'reading' | 'final';
	created_at: number | null;
	version_no: number | null;
	trigger_type: string | null;
	major: boolean;
	used_by_ai: boolean;
	text?: string;
	content_json?: import('$lib/utils/writing-document').WritingNode | null;
};
export type SubmissionProcess = {
	snapshots: ProcessSnapshot[];
	event_snapshots: Record<string, string>;
	default_before_id: string;
	default_after_id: string;
	final_version_id: string;
	round_no: number;
};
export type ProcessComparison = {
	before: ProcessSnapshot & { text: string };
	after: ProcessSnapshot & { text: string };
	blocks: Array<{ op: string; old_text: string; new_text: string }>;
	unchanged: boolean;
	structure_changed?: boolean;
	final_version_id: string;
};
export const getSubmissionProcess = async (
	token: string,
	id: string,
	finalVersionId: string
): Promise<SubmissionProcess> => {
	const params = new URLSearchParams({ expected_final_version_id: finalVersionId });
	const res = await fetch(`${WEBUI_API_BASE_URL}/teacher/submissions/${id}/process?${params}`, {
		headers: withAuth(token)
	});
	return handleJson(res);
};
export const compareSubmissionProcess = async (
	token: string,
	id: string,
	finalVersionId: string,
	before: string,
	after: string
): Promise<ProcessComparison> => {
	const params = new URLSearchParams({ expected_final_version_id: finalVersionId, before, after });
	const res = await fetch(
		`${WEBUI_API_BASE_URL}/teacher/submissions/${id}/process/compare?${params}`,
		{ headers: withAuth(token) }
	);
	return handleJson(res);
};
