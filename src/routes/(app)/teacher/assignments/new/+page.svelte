<script lang="ts">
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';

	import {
		getTeacherAssignment,
		getTeacherAssignmentDefaults,
		getTeacherClassrooms,
		getTeacherReflectionQuestionSets
	} from '$lib/apis/education';
	import type {
		ReflectionQuestionSet,
		ThinkingControl,
		ThinkingSetting
	} from '$lib/apis/education';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import AssignmentForm from '$lib/components/education/AssignmentForm.svelte';
	import TeachingPreparationPanel from '$lib/components/education/TeachingPreparationPanel.svelte';
	import { RW_CANVAS_BG } from '$lib/components/education/authoring-styles';
	import { assignmentFromPreparation, type Preparation } from '$lib/apis/education/teaching';
	import { loadDraft, type DraftBackup } from '$lib/utils/preparation-autosave';
	import { user } from '$lib/stores';
	import EduStateCard from '$lib/components/education/EduStateCard.svelte';
	import {
		adaptDefaultReflectionQuestions,
		cloneReflectionQuestions
	} from '$lib/utils/reflection-questions';
	import {
		applyTeachingDefaults,
		draftThinkingFrom,
		getDefaultRubricCriteria,
		rubricTotal,
		type AssignmentDraft,
		type DefaultRubrics
	} from '$lib/utils/assignment-form';
	import { resolveErrorMessage } from '$lib/utils/education';

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	let allowedTaskModes: import('$lib/apis/education').TaskMode[] = [];
	let photoTranscriptionModel: import('$lib/apis/education').ImageParsingModelView | null = null;
	let imageParsingModel: import('$lib/apis/education').ImageParsingModelView | null = null;
	let teachingConfigs: Partial<
		Record<import('$lib/apis/education').TaskMode, import('$lib/apis/education').TeachingConfig>
	> = {};
	let classrooms = [];
	let selectedClassroomIds = new Set<string>();
	let reflectionQuestionSets: ReflectionQuestionSet[] = [];
	let reflectionNotice = '';
	let draft: AssignmentDraft = {
		photoTranscriptionEnabled: false,
		imageReadingEnabled: false,
		scoringMode: 'dimensions',
		title: '',
		description: '',
		dueAt: '',
		scoreMax: '100',
		coachingStyle: 'balanced',
		taskMode: 'from_scratch',
		challengeEnabled: false,
		challengeRounds: 3,
		challengeFocusKeys: [],
		reflectionQuestions: [],
		rubricCriteria: getDefaultRubricCriteria(undefined, 'from_scratch', t),
		...draftThinkingFrom(null)
	};
	let thinkingPolicy: { control: ThinkingControl; default: ThinkingSetting } | null = null;
	let rubricDefaults: DefaultRubrics = {};
	let loading = true;
	let initialPreparation: Preparation | null = null;
	let initialBackup: DraftBackup | undefined;
	let preparationReady = false;
	let loadError = '';

	let formRef: AssignmentForm | undefined;
	let sections: Array<{ id: string; label: string; complete?: boolean }> = [];

	onMount(async () => {
		try {
			const [teacherClassrooms, questionSets, assignmentDefaults] = await Promise.all([
				getTeacherClassrooms(localStorage.token),
				getTeacherReflectionQuestionSets(localStorage.token).catch((error) => {
					console.error(error);
					return [];
				}),
				getTeacherAssignmentDefaults(localStorage.token)
			]);
			classrooms = teacherClassrooms;
			allowedTaskModes = assignmentDefaults.allowed_task_modes;
			teachingConfigs = assignmentDefaults.teaching_configs;
			photoTranscriptionModel = assignmentDefaults.photo_transcription_model;
			imageParsingModel = assignmentDefaults.image_parsing_model;
			draft.coachingStyle = assignmentDefaults.coaching_style;
			thinkingPolicy = assignmentDefaults.thinking;
			rubricDefaults = assignmentDefaults.rubrics;
			if (assignmentDefaults.task_mode)
				draft = applyTeachingDefaults(draft, teachingConfigs[assignmentDefaults.task_mode]!);
			reflectionQuestionSets = questionSets;
			const params = get(page).url.searchParams;
			const presetClassroomId = params.get('classroomId');
			const duplicateFromId = params.get('from');
			const presetChallengeFocus = params.get('challengeFocus');

			if (duplicateFromId && !params.has('preparation')) {
				try {
					const source = await getTeacherAssignment(localStorage.token, duplicateFromId);
					if (!allowedTaskModes.includes(source.assignment.task_mode))
						throw new Error(t('此作业类型未获授权，不能复制。请联系管理员。'));
					draft = {
						scoringMode: source.assignment.scoring_mode,
						title: source.assignment.title ?? '',
						description: source.assignment.description ?? '',
						dueAt: '',
						scoreMax: String(source.assignment.score_max),
						coachingStyle: source.assignment.coaching_style,
						taskMode: source.assignment.task_mode,
						draftMinChars: source.assignment.draft_min_chars || undefined,
						photoTranscriptionEnabled: source.assignment.photo_transcription_enabled,
						imageReadingEnabled: source.assignment.image_reading_enabled,
						challengeEnabled: source.assignment.challenge_enabled ?? false,
						challengeRounds: source.assignment.challenge_rounds ?? 3,
						challengeFocusKeys: [...(source.assignment.challenge_focus_keys ?? [])],
						reflectionQuestions: cloneReflectionQuestions(
							source.assignment.reflection_questions ?? []
						),
						rubricCriteria: source.assignment.rubric_schema.criteria.map((criterion) => ({
							key: criterion.key,
							label: criterion.label,
							maxScore: String(criterion.max_score)
						})),
						...draftThinkingFrom(source.assignment.model_params)
					};
					reflectionNotice = t('Copied the reflection questions from "{{title}}".', {
						title: source.assignment.title
					});
					if (source.assignment.classroom_id) {
						selectedClassroomIds = new Set([source.assignment.classroom_id]);
					}
				} catch (error) {
					toast.error(resolveErrorMessage(error, t));
				}
			}

			if (presetChallengeFocus && allowedTaskModes.includes('from_scratch')) {
				if (draft.taskMode !== 'from_scratch' && !duplicateFromId) {
					draft.rubricCriteria = getDefaultRubricCriteria(rubricDefaults, 'from_scratch', t);
					draft.scoreMax = rubricTotal(draft.rubricCriteria);
				}
				draft.taskMode = 'from_scratch';
				draft.reflectionQuestions = adaptDefaultReflectionQuestions(
					draft.reflectionQuestions,
					t,
					'from_scratch'
				);
				draft.challengeEnabled = true;
				draft.challengeFocusKeys = [presetChallengeFocus];
			}

			if (selectedClassroomIds.size === 0) {
				const initial = presetClassroomId || classrooms[0]?.classroom?.id;
				if (initial) {
					selectedClassroomIds = new Set([initial]);
				}
			}
			const preparationId = params.get('preparation');
			if (preparationId) {
				const restored = await loadDraft(get(user)!.id, preparationId);
				initialPreparation = restored.preparation;
				initialBackup = restored.backup;
				if ((initialBackup?.assignmentId ?? initialPreparation?.assignment_id) != null)
					throw new Error('Preparation does not belong to this assignment');
				if (initialPreparation?.published) {
					await goto('/teacher/assignments');
					return;
				}
				const payload = initialBackup?.payload ?? initialPreparation!.payload;
				draft = assignmentFromPreparation(payload.assignment);
				selectedClassroomIds = new Set(payload.assignment.classroom_ids);
			}
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
	});
</script>

<TeacherPageShell
	width="6xl"
	crumbs={[{ label: $i18n.t('Assignments'), href: '/teacher/assignments' }]}
	title={$i18n.t('Create Assignment')}
>
	<div class="min-h-full {RW_CANVAS_BG}">
		<div class="mx-auto max-w-6xl px-4 py-5">
			{#if loadError}
				<EduStateCard tone="error">{loadError}</EduStateCard>
			{:else if loading}
				<EduStateCard>{$i18n.t('Loading classrooms...')}</EduStateCard>
			{:else if !allowedTaskModes.length}
				<EduStateCard>{$i18n.t('请联系管理员开通可布置的作业类型。')}</EduStateCard>
			{:else}
				<TeachingPreparationPanel
					bind:ready={preparationReady}
					bind:draft
					bind:selectedClassroomIds
					template={teachingConfigs[draft.taskMode]!}
					{initialPreparation}
					{initialBackup}
					{thinkingPolicy}
					{sections}
					onNavigateSection={(id) => formRef?.openSection(id)}
					backHref="/teacher/assignments"
				>
					<svelte:fragment slot="form">
						<fieldset disabled={!preparationReady} class="min-w-0">
							<AssignmentForm
								bind:this={formRef}
								bind:sections
								embedded
								{photoTranscriptionModel}
								{imageParsingModel}
								{allowedTaskModes}
								{teachingConfigs}
								bind:draft
								bind:selectedClassroomIds
								multiClassroom
								{classrooms}
								{reflectionQuestionSets}
								{reflectionNotice}
								{thinkingPolicy}
							/>
						</fieldset>
					</svelte:fragment>
				</TeachingPreparationPanel>
			{/if}
		</div>
	</div>
</TeacherPageShell>
