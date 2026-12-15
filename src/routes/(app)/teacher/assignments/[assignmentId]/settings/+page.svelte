<script lang="ts">
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';

	import {
		deleteAssignment,
		setAssignmentVisibility,
		getTeacherAssignment,
		getTeacherAssignmentDefaults,
		getTeacherClassrooms,
		getTeacherReflectionQuestionSets,
		updateAssignment
	} from '$lib/apis/education';
	import type {
		ReflectionQuestionSet,
		ThinkingControl,
		ThinkingSetting
	} from '$lib/apis/education';
	import AssignmentAiSummary from '$lib/components/education/AssignmentAiSummary.svelte';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import AssignmentForm from '$lib/components/education/AssignmentForm.svelte';
	import AssignmentChangeReason from '$lib/components/education/AssignmentChangeReason.svelte';
	import TeachingPreparationPanel from '$lib/components/education/TeachingPreparationPanel.svelte';
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	import Modal from '$lib/components/common/Modal.svelte';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_CANVAS_BG,
		RW_PAPER_SHEET
	} from '$lib/components/education/authoring-styles';
	import { taskTypeLabel } from '$lib/utils/task-types';
	import { THINKING_SETTING_TEXT } from '$lib/utils/ai-steps';
	import EduButton from '$lib/components/education/EduButton.svelte';
	import EduStateCard from '$lib/components/education/EduStateCard.svelte';
	import { assignmentTabs } from '$lib/components/education/teacher-nav';
	import {
		buildAssignmentPayload,
		draftThinkingFrom,
		type AssignmentDraft
	} from '$lib/utils/assignment-form';
	import { resolveErrorMessage, toLocalDateTimeInput } from '$lib/utils/education';

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	const assignmentId = $page.params.assignmentId;

	let allowedTaskModes: import('$lib/apis/education').TaskMode[] = [];
	let photoTranscriptionModel: import('$lib/apis/education').ImageParsingModelView | null = null;
	let imageParsingModel: import('$lib/apis/education').ImageParsingModelView | null = null;
	let teachingConfigs: Partial<
		Record<import('$lib/apis/education').TaskMode, import('$lib/apis/education').TeachingConfig>
	> = {};
	let changeSummary = '';
	let showSaveConfirm = false;
	let pendingPayload: Parameters<typeof updateAssignment>[2] | null = null;
	let changePreview: Array<{ label: string; before: string; after: string }> = [];
	let adoptLatest = false;
	let item = null;
	let classrooms = [];
	let reflectionQuestionSets: ReflectionQuestionSet[] = [];
	let draft: AssignmentDraft | null = null;
	let classroomId = '';
	let loading = true;
	let loadError = '';
	let saving = false;
	let changingVisibility = false;
	const toggleVisibility = async () => {
		if (changingVisibility) return;
		changingVisibility = true;
		try {
			const assignment = await setAssignmentVisibility(
				localStorage.token,
				assignmentId,
				!item.assignment.hidden
			);
			item = { ...item, assignment };
			toast.success(
				t(assignment.hidden ? 'Assignment hidden.' : 'Assignment visible to students.')
			);
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			changingVisibility = false;
		}
	};
	let saveError = '';
	let showDeleteConfirm = false;
	let thinkingPolicy: { control: ThinkingControl; default: ThinkingSetting } | null = null;
	let aiSummaryVersion = 0;

	$: hasSubmissions = (item?.submission_count ?? 0) > 0;

	const syncDraft = () => {
		const assignment = item.assignment;
		classroomId = assignment.classroom_id || '';
		draft = {
			scoringMode: assignment.scoring_mode,
			title: assignment.title || '',
			description: assignment.description || '',
			dueAt: assignment.due_at ? toLocalDateTimeInput(assignment.due_at) : '',
			scoreMax: String(assignment.score_max),
			coachingStyle: assignment.coaching_style,
			taskMode: assignment.task_mode,
			draftMinChars: assignment.draft_min_chars || undefined,
			photoTranscriptionEnabled: assignment.photo_transcription_enabled,
			imageReadingEnabled: assignment.image_reading_enabled,
			challengeEnabled: assignment.challenge_enabled ?? false,
			challengeRounds: assignment.challenge_rounds ?? 3,
			challengeFocusKeys: [...(assignment.challenge_focus_keys ?? [])],
			reflectionQuestions: (assignment.reflection_questions ?? []).map((question) => ({
				...question,
				options: [...question.options]
			})),
			rubricCriteria: assignment.rubric_schema.criteria.map((criterion) => ({
				key: criterion.key,
				label: criterion.label,
				maxScore: String(criterion.max_score)
			})),
			...draftThinkingFrom(assignment.model_params)
		};
	};

	const loadData = async () => {
		const [assignmentItem, teacherClassrooms, questionSets, assignmentDefaults] = await Promise.all(
			[
				getTeacherAssignment(localStorage.token, assignmentId),
				getTeacherClassrooms(localStorage.token),
				getTeacherReflectionQuestionSets(localStorage.token).catch((error) => {
					console.error(error);
					return [];
				}),
				getTeacherAssignmentDefaults(localStorage.token)
			]
		);
		allowedTaskModes = assignmentDefaults.allowed_task_modes;
		teachingConfigs = assignmentDefaults.teaching_configs;
		photoTranscriptionModel = assignmentDefaults.photo_transcription_model;
		imageParsingModel = assignmentDefaults.image_parsing_model;
		thinkingPolicy = assignmentDefaults.thinking;
		classrooms = teacherClassrooms;
		reflectionQuestionSets = questionSets;
		item = assignmentItem;
		syncDraft();
	};

	const save = async () => {
		if (!classroomId) {
			toast.error(t('Classroom is required.'));
			return;
		}
		const { payload, error } = buildAssignmentPayload(draft, t, thinkingPolicy?.control);
		if (error) {
			toast.error(error);
			return;
		}
		if (draft.dueAt === toLocalDateTimeInput(item.assignment.due_at)) {
			payload.due_at = item.assignment.due_at;
		}
		pendingPayload = {
			...payload,
			expected_config_revision: item.assignment.config_revision,
			change_summary: '',
			adopt_latest_teaching_config: adoptLatest,
			classroom_id: classroomId
		};
		const labels = {
			title: 'Assignment title',
			description: 'Assignment description',
			due_at: 'Due At',
			score_max: 'Maximum Score',
			scoring_mode: 'Scoring',
			rubric_schema: 'Rubric',
			reflection_questions: 'Reflection Before Submitting',
			task_mode: 'Assignment type',
			coaching_style: 'AI Coaching Style',
			draft_min_chars: '初稿最低字数',
			photo_transcription_enabled: '照片转正文',
			image_reading_enabled: 'AI 读取参考图片',
			challenge_enabled: 'AI Reader Check Before Submitting',
			challenge_rounds: 'Rounds',
			challenge_focus_keys: 'Rubric',
			model_params: 'AI Coaching',
			classroom_id: 'Classroom'
		};
		const describe = (key: string, value: unknown) => {
			if (value == null || value === '') return t('无');
			if (key === 'due_at') return new Date(Number(value) * 1000).toLocaleString();
			if (key === 'task_mode')
				return t(taskTypeLabel(value as import('$lib/apis/education').TaskMode));
			if (key === 'coaching_style')
				return t(
					(
						{ socratic: 'Socratic', balanced: 'Balanced', hands_off: 'Hands-off' } as Record<
							string,
							string
						>
					)[String(value)] ?? String(value)
				);
			if (key === 'classroom_id')
				return classrooms.find((c) => c.classroom.id === value)?.classroom.name ?? String(value);
			if (key === 'scoring_mode') return t(value === 'total' ? '仅总分与总评' : '按维度评分');
			if (key === 'rubric_schema')
				return (
					((value as { criteria?: Array<{ label: string; max_score: number }> })?.criteria ?? [])
						.map((c) => `${c.label} · ${c.max_score}`)
						.join('\n') || t('无')
				);
			if (key === 'reflection_questions')
				return (
					(value as Array<{ prompt: string; required: boolean; options: string[] }>)
						.map(
							(q) =>
								`${q.prompt} (${t(q.required ? 'Required' : 'Optional')})${q.options.length ? '\n' + q.options.join(' / ') : ''}`
						)
						.join('\n\n') || t('无')
				);
			if (typeof value === 'boolean') return t(value ? 'On' : 'Off');
			if (key === 'challenge_focus_keys')
				return (value as string[])
					.map((id) => draft.rubricCriteria.find((c) => c.key === id)?.label ?? id)
					.join(' / ');
			if (key === 'model_params') {
				const params = value as {
					thinking?: keyof typeof THINKING_SETTING_TEXT;
					students_choose_thinking?: boolean;
				};
				return `${t(THINKING_SETTING_TEXT[params.thinking ?? 'model_default'])} · ${t(params.students_choose_thinking ? 'Students may turn thinking off' : 'Admin only')}`;
			}
			return String(value);
		};
		changePreview = Object.keys(labels)
			.filter(
				(key) =>
					key in pendingPayload &&
					JSON.stringify(pendingPayload[key] ?? '') !== JSON.stringify(item.assignment[key] ?? '')
			)
			.map((key) => ({
				label: t(labels[key]),
				before: describe(key, item.assignment[key]),
				after: describe(key, pendingPayload[key])
			}));
		if (
			adoptLatest &&
			item.assignment.teaching_config.version !== teachingConfigs[draft.taskMode]?.version
		)
			changePreview.push({
				label: t('AI 辅导说明'),
				before: `v${item.assignment.teaching_config.version}`,
				after: `v${teachingConfigs[draft.taskMode]?.version}`
			});
		if (!changePreview.length) {
			toast.info(t('没有需要保存的修改。'));
			return;
		}
		saveError = '';
		showSaveConfirm = true;
	};

	const confirmSave = async () => {
		if (!pendingPayload || saving || !changeSummary.trim()) return;
		saving = true;
		saveError = '';
		try {
			await updateAssignment(localStorage.token, assignmentId, {
				...pendingPayload,
				change_summary: changeSummary.trim()
			});
			showSaveConfirm = false;
			changeSummary = '';
			adoptLatest = false;
			await loadData();
			aiSummaryVersion += 1;
			toast.success(t('Assignment updated.'));
		} catch (error) {
			saveError = resolveErrorMessage(error, t);
			toast.error(saveError);
		} finally {
			saving = false;
		}
	};

	const remove = async () => {
		try {
			await deleteAssignment(localStorage.token, assignmentId);
			toast.success(t('Assignment deleted.'));
			goto('/teacher/assignments');
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	onMount(async () => {
		try {
			await loadData();
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
	});
</script>

<TeacherPageShell
	crumbs={[{ label: $i18n.t('Assignments'), href: '/teacher/assignments' }]}
	title={item?.assignment?.title ?? ''}
	tabs={assignmentTabs(assignmentId)}
>
	<div class="min-h-full {RW_CANVAS_BG}">
		<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
			{#if loading}
				<EduStateCard>{$i18n.t('Loading assignment...')}</EduStateCard>
			{:else if loadError}
				<EduStateCard tone="error">{loadError}</EduStateCard>
			{:else if draft}
				{#if draft.taskMode !== 'revise_argument'}
					{#key aiSummaryVersion}
						<AssignmentAiSummary {assignmentId} />
					{/key}
				{/if}

				<AssignmentForm
					{photoTranscriptionModel}
					{imageParsingModel}
					{allowedTaskModes}
					{teachingConfigs}
					teachingSnapshot={item.assignment.teaching_config}
					bind:draft
					bind:classroomId
					{classrooms}
					{hasSubmissions}
					taskModeLocked={item?.task_mode_locked ?? false}
					{reflectionQuestionSets}
					currentAssignmentId={assignmentId}
					{thinkingPolicy}
				>
					<svelte:fragment slot="rail">
						<div class="{RW_PAPER_SHEET} space-y-3 p-4">
							<p
								class="rounded-lg bg-sky-50 px-3 py-2 text-xs leading-relaxed text-sky-800 dark:bg-sky-950/40 dark:text-sky-200"
							>
								{$i18n.t('修改作业设置需填写修改说明；隐藏和恢复显示除外。')}
							</p>
							{#if item.assignment.change_summary}
								<p
									class="whitespace-pre-wrap break-words text-xs text-[#647084] dark:text-gray-400"
								>
									{$i18n.t('最近修改说明')}：{item.assignment.change_summary}
								</p>
							{/if}
							{#if !item.task_mode_locked && draft.taskMode !== 'revise_argument'}
								<label
									class="flex cursor-pointer items-center gap-2 text-xs text-[#253448] dark:text-gray-200"
								>
									<input
										type="checkbox"
										class="h-4 w-4 rounded accent-[#20406A]"
										bind:checked={adoptLatest}
									/>
									<span>{$i18n.t('采用该类型最新教学配置')}</span>
								</label>
							{/if}
							<button
								type="button"
								class="{RW_BTN_PRIMARY} w-full"
								disabled={saving}
								on:click={save}
							>
								{saving ? $i18n.t('Saving...') : $i18n.t('Save Changes')}
							</button>
						</div>
					</svelte:fragment>

					<svelte:fragment slot="footer">
						{#if draft.taskMode === 'revise_argument'}
							<TeachingPreparationPanel
								bind:draft
								assignment={item.assignment}
								template={teachingConfigs.revise_argument}
							/>
						{/if}

						<div class="grid gap-4 md:grid-cols-2">
							<div class="{RW_PAPER_SHEET} flex flex-col justify-between gap-3 p-4">
								<div>
									<h2 class="text-sm font-semibold text-[#253448] dark:text-gray-100">
										{$i18n.t(
											item.assignment.hidden ? 'Hidden Assignment' : 'Assignment Visibility'
										)}
									</h2>
									<p class="mt-1 text-xs leading-relaxed text-[#647084] dark:text-gray-400">
										{$i18n.t(
											'Hidden assignments are unavailable to students. Writing and submissions are preserved, and you can show the assignment again.'
										)}
									</p>
								</div>
								<div class="flex justify-end">
									<button
										type="button"
										class={RW_BTN_SECONDARY}
										disabled={changingVisibility}
										on:click={toggleVisibility}
									>
										{$i18n.t(item.assignment.hidden ? 'Show Assignment' : 'Hide Assignment')}
									</button>
								</div>
							</div>

							<div
								class="flex flex-col justify-between gap-3 rounded-xl border border-red-200 bg-white p-4 shadow-[0_1px_2px_rgba(21,49,78,0.04)] dark:border-red-900/60 dark:bg-gray-900"
							>
								<div>
									<h2 class="text-sm font-semibold text-red-700 dark:text-red-400">
										{$i18n.t('Danger Zone')}
									</h2>
									<div class="mt-1 text-xs font-medium text-[#253448] dark:text-gray-200">
										{$i18n.t('Delete Assignment')}
									</div>
									<div class="mt-0.5 text-xs text-[#647084] dark:text-gray-400">
										{$i18n.t('Only assignments without any student activity can be deleted.')}
									</div>
								</div>
								<div class="flex justify-end">
									<EduButton variant="danger" size="sm" on:click={() => (showDeleteConfirm = true)}>
										{$i18n.t('Delete')}
									</EduButton>
								</div>
							</div>
						</div>
					</svelte:fragment>
				</AssignmentForm>
			{/if}
		</div>
	</div>

	<Modal size="lg" bind:show={showSaveConfirm} title={$i18n.t('请核对本次修改')} busy={saving}>
		<p class="my-2 text-sm">
			{$i18n.t('已开始但尚未提交')}：{item?.writing_count ?? 0}；{$i18n.t(
				'已提交'
			)}：{item?.submission_count ?? 0}
		</p>
		<p class="mb-3 text-xs text-gray-500">
			{$i18n.t('新要求作用于之后的辅导与提交，历史记录保留原内容。')}
		</p>
		{#if pendingPayload?.due_at && pendingPayload.due_at < Date.now() / 1000}<p
				class="mb-3 text-sm text-amber-700"
			>
				{$i18n.t('新的截止时间将立即停止尚未获得延期的学生写作。')}
			</p>{/if}
		{#each changePreview as change}
			<section class="mb-4 rounded-xl border p-3 dark:border-gray-700">
				<h3 class="mb-2 text-sm font-medium">{change.label}</h3>
				<div class="grid gap-3 text-sm sm:grid-cols-2">
					<div>
						<div class="text-xs text-gray-500">{$i18n.t('修改前')}</div>
						<p class="whitespace-pre-wrap break-words">{change.before}</p>
					</div>
					<div>
						<div class="text-xs text-gray-500">{$i18n.t('修改后')}</div>
						<p class="whitespace-pre-wrap break-words">{change.after}</p>
					</div>
				</div>
			</section>
		{/each}
		<AssignmentChangeReason
			id="assignment-change-reason"
			bind:value={changeSummary}
			disabled={saving}
		/>
		{#if saveError}<p role="alert" class="mt-3 text-sm text-red-600">{saveError}</p>{/if}
		<svelte:fragment slot="footer">
			<EduButton disabled={saving} on:click={() => (showSaveConfirm = false)}
				>{$i18n.t('Cancel')}</EduButton
			><EduButton
				variant="primary"
				disabled={saving || !changeSummary.trim()}
				on:click={confirmSave}>{$i18n.t('确认保存')}</EduButton
			>
		</svelte:fragment>
	</Modal>

	<ConfirmDialog
		confirmLabel={$i18n.t('Delete')}
		variant="danger"
		bind:show={showDeleteConfirm}
		title={$i18n.t('Delete Assignment')}
		message={$i18n.t(
			'Only assignments without any student activity can be deleted. This cannot be undone. Continue?'
		)}
		on:confirm={remove}
	/>
</TeacherPageShell>
