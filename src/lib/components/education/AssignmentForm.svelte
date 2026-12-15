<script lang="ts">
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	let confirmation: ConfirmDialog;
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext } from 'svelte';
	import { get } from 'svelte/store';

	import { config } from '$lib/stores';
	import { TASK_TYPES, isRevision } from '$lib/utils/task-types';
	import { applyTeachingDefaults } from '$lib/utils/assignment-form';
	import type { TeachingConfig } from '$lib/apis/education';

	import type {
		ReflectionQuestionSet,
		TaskMode,
		ThinkingControl,
		ThinkingSetting
	} from '$lib/apis/education';
	import { rubricTotal, type AssignmentDraft } from '$lib/utils/assignment-form';
	import { getClassroomDisplayName } from '$lib/utils/education';
	import EduDateTimeField from './EduDateTimeField.svelte';
	import RubricCriteriaEditor from './RubricCriteriaEditor.svelte';
	import CoachingStyleSelector from './CoachingStyleSelector.svelte';
	import ChallengeSettings from './ChallengeSettings.svelte';
	import AssignmentThinkingSettings from './AssignmentThinkingSettings.svelte';
	import AssignmentImageReadingSettings from './AssignmentImageReadingSettings.svelte';
	import AuthoringSectionNav from './AuthoringSectionNav.svelte';
	import { THINKING_SETTING_TEXT } from '$lib/utils/ai-steps';
	import ReflectionQuestionsEditor from './ReflectionQuestionsEditor.svelte';
	import {
		RW_FIELD,
		RW_FIELD_SM,
		RW_LABEL,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_WARM_STRIP,
		rwChoiceClass
	} from './authoring-styles';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import { disclosure } from '$lib/utils/disclosure';

	export let draft: AssignmentDraft;
	export let photoTranscriptionModel: import('$lib/apis/education').ImageParsingModelView | null =
		null;
	export let imageParsingModel: import('$lib/apis/education').ImageParsingModelView | null = null;
	export let allowedTaskModes: TaskMode[] = [];
	export let teachingConfigs: Partial<Record<TaskMode, TeachingConfig>> = {};
	export let teachingSnapshot: TeachingConfig | null = null;
	$: shownTeaching =
		teachingSnapshot?.task_mode === draft.taskMode
			? teachingSnapshot
			: teachingConfigs[draft.taskMode];
	export let classrooms: Array<{ classroom: { id: string; name: string } }> = [];
	/** 新建:可多选班级,一次发到多个班。编辑:单选。 */
	export let multiClassroom = false;
	export let selectedClassroomIds: Set<string> = new Set();
	export let classroomId = '';
	/** 已有提交后班级锁定；评分设置仍可编辑。 */
	export let hasSubmissions = false;
	export let reflectionQuestionSets: ReflectionQuestionSet[] = [];
	export let reflectionNotice = '';
	export let currentAssignmentId = '';
	/** 有学生交了初稿或已有提交后,作业形式锁定(后端同样拒绝)。 */
	export let taskModeLocked = false;
	/** 管理员对辅导对话思考档位的下放方式与默认;仅管理员时表单不显示思考设置。 */
	export let thinkingPolicy: { control: ThinkingControl; default: ThinkingSetting } | null = null;
	/** 嵌入模式：只渲染左侧连续纸面，由外部（如 TeachingPreparationPanel）接管右侧 Sticky 总控栏。 */
	export let embedded = false;
	export let sections: Array<{ id: string; label: string; complete?: boolean }> = [];

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	// 管理员可以关掉辅导风格(怎么辅导全写在任务说明里),这时表单不出现档位。
	$: coachingEnabled =
		!isRevision(draft.taskMode) && ($config?.features?.enable_education_coaching_styles ?? true);
	$: thinkingDelegated =
		draft.taskMode !== 'revise_argument' && !!thinkingPolicy && thinkingPolicy.control !== 'admin';
	const hasCoachingSettings = true;
	$: hasReaderCheck = !isRevision(draft.taskMode) && draft.scoringMode === 'dimensions';
	$: aiSectionLabel =
		draft.taskMode === 'revise_argument'
			? '素材与识图'
			: hasCoachingSettings && hasReaderCheck
				? 'AI Coaching & Reader Check'
				: hasCoachingSettings
					? 'AI Coaching'
					: 'AI Reader Check';
	$: showAiSection = hasCoachingSettings || hasReaderCheck;
	$: sections = [
		{
			id: 'assignment-basics',
			label: 'Basics',
			complete: Boolean(
				draft.title.trim() &&
				draft.dueAt &&
				(multiClassroom ? selectedClassroomIds.size > 0 : Boolean(classroomId))
			)
		},
		{
			id: 'assignment-scoring',
			label: 'Scoring',
			complete:
				draft.scoringMode === 'total'
					? Number(draft.scoreMax) > 0
					: draft.rubricCriteria.length > 0 &&
						draft.rubricCriteria.every((c) => c.label.trim() && Number(c.maxScore) > 0)
		},
		...(showAiSection ? [{ id: 'assignment-ai', label: aiSectionLabel }] : []),
		{ id: 'assignment-reflection', label: 'Reflection Before Submitting' },
		...(draft.taskMode === 'revise_argument'
			? [{ id: 'assignment-teaching', label: 'AI 辅导与试教' }]
			: [])
	];
	const COACHING_TITLES = { socratic: 'Socratic', balanced: 'Balanced', hands_off: 'Hands-off' };
	const TASK_MODES = TASK_TYPES;

	let aiOpen = true;
	let reflectionOpen = true;

	export function openSection(id: string) {
		if (id === 'assignment-ai') aiOpen = true;
		if (id === 'assignment-reflection') reflectionOpen = true;
		if (typeof document !== 'undefined') {
			requestAnimationFrame(() => {
				document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
			});
		}
	}

	$: if (draft.scoringMode === 'dimensions') draft.scoreMax = rubricTotal(draft.rubricCriteria);
	$: isReviseDraft = isRevision(draft.taskMode);
	$: taskModeHint = TASK_MODES.find((mode) => mode.key === draft.taskMode)?.hint ?? '';
	$: aiSummary = [
		t(draft.photoTranscriptionEnabled ? '照片转正文已开启' : '照片转正文已关闭'),
		t(draft.imageReadingEnabled ? '参考图片识读已开启' : '参考图片识读已关闭'),
		...(coachingEnabled ? [t(COACHING_TITLES[draft.coachingStyle])] : []),
		...(thinkingDelegated && draft.thinking
			? [t('Thinking: {{level}}', { level: t(THINKING_SETTING_TEXT[draft.thinking]) })]
			: []),
		...(isReviseDraft
			? []
			: [
					draft.challengeEnabled
						? t('AI reader check on · {{count}} rounds', { count: draft.challengeRounds })
						: t('AI reader check off')
				])
	].join(' · ');
	$: reflectionSummary = isReviseDraft
		? t('{{count}} reflection questions', {
				count: draft.reflectionQuestions.length
			})
		: t('{{count}} reflection questions, plus "Did you use AI?"', {
				count: draft.reflectionQuestions.length
			});

	const chooseTaskMode = async (taskMode: TaskMode) => {
		if (taskMode === draft.taskMode || !allowedTaskModes.includes(taskMode)) return;
		const next = teachingConfigs[taskMode];
		if (!next) return;
		if (
			!(await confirmation.ask({
				title: t('切换作业类型'),
				message: t('切换类型会采用目标类型的教学规则、默认说明、评分与反思，请确认替换这些字段。'),
				confirmLabel: t('确认切换')
			}))
		)
			return;
		draft = applyTeachingDefaults(draft, next);
		teachingSnapshot = null;
	};

	const toggleClassroom = (id: string) => {
		const next = new Set(selectedClassroomIds);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		selectedClassroomIds = next;
	};
</script>

<div
	class={embedded
		? 'min-w-0'
		: 'grid min-w-0 grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_19rem] lg:items-start'}
>
	<div class="min-w-0 space-y-5">
		<div class="{RW_PAPER_SHEET} divide-y divide-[#ECEFF3] dark:divide-gray-800">
			<!-- 1 · 基本信息 -->
			<section id="assignment-basics" class="grid min-w-0 grid-cols-1 scroll-mt-4 gap-4 p-5">
				<div class="flex items-center gap-2">
					<span class={RW_SECTION_BADGE}>1</span>
					<h2 class="text-sm font-semibold text-[#253448] dark:text-gray-100">
						{$i18n.t('Basics')}
					</h2>
				</div>

				<!-- 作业形式 + 截止时间 并排二维布局 -->
				<div class="grid gap-4 md:grid-cols-2">
					<div class="space-y-1.5">
						<div class={RW_LABEL}>{$i18n.t('Assignment type')}</div>
						<div class="flex flex-wrap gap-1.5">
							{#each TASK_MODES.filter((mode) => allowedTaskModes.includes(mode.key) || (currentAssignmentId && mode.key === draft.taskMode)) as mode}
								<button
									type="button"
									class={rwChoiceClass(draft.taskMode === mode.key)}
									aria-pressed={draft.taskMode === mode.key}
									disabled={taskModeLocked || !allowedTaskModes.includes(mode.key)}
									on:click={() => chooseTaskMode(mode.key)}
								>
									{$i18n.t(mode.title)}
								</button>
							{/each}
						</div>
						<div class="text-xs text-[#647084] dark:text-gray-400">{$i18n.t(taskModeHint)}</div>
						{#if isReviseDraft}
							<label class="flex items-center gap-2 pt-1 text-xs text-[#4A596D] dark:text-gray-300">
								<span class="shrink-0 font-medium">{$i18n.t('初稿最低字数')}</span>
								<input
									type="number"
									min="0"
									max="200000"
									step="1"
									bind:value={draft.draftMinChars}
									placeholder={$i18n.t('不限字数')}
									class="w-32 {RW_FIELD_SM}"
								/>
							</label>
						{/if}
						{#if allowedTaskModes.length < TASK_MODES.length && !taskModeLocked}
							<p class="text-[11px] text-[#647084] dark:text-gray-400">
								{$i18n.t('可布置的作业类型由管理员设置。如需其他类型，请联系管理员。')}
							</p>
						{/if}
						{#if taskModeLocked}
							<div class="text-[11px] text-amber-700 dark:text-amber-400">
								{$i18n.t('The assignment type is locked once a student has started.')}
							</div>
						{/if}
					</div>

					<div class="space-y-1.5">
						<div class={RW_LABEL}>{$i18n.t('Due At')}</div>
						<EduDateTimeField bind:value={draft.dueAt} required className="w-full {RW_FIELD}" />
					</div>
				</div>

				<!-- 班级选择 -->
				<div class="space-y-1.5">
					<div class="flex items-center justify-between gap-2">
						<div class={RW_LABEL}>{$i18n.t('Classroom')}</div>
						{#if multiClassroom}
							<div class="text-[11px] text-[#647084] dark:text-gray-400">
								{$i18n.t('{{count}} selected', { count: selectedClassroomIds.size })}
							</div>
						{/if}
					</div>
					{#if multiClassroom}
						<div class="flex flex-wrap gap-1.5">
							{#each classrooms as item}
								{@const active = selectedClassroomIds.has(item.classroom.id)}
								<button
									type="button"
									class={rwChoiceClass(active, true)}
									aria-pressed={active}
									on:click={() => toggleClassroom(item.classroom.id)}
								>
									{#if active}<span aria-hidden="true">✓</span>{/if}
									<span>{getClassroomDisplayName(item.classroom.name, t)}</span>
								</button>
							{/each}
						</div>
						<div class="text-xs text-[#647084] dark:text-gray-400">
							{$i18n.t('Select one or more classrooms; the assignment is published to each.')}
						</div>
					{:else}
						<select
							bind:value={classroomId}
							disabled={hasSubmissions}
							class="w-full {RW_FIELD} disabled:opacity-60"
						>
							{#each classrooms as item}
								<option value={item.classroom.id}>
									{getClassroomDisplayName(item.classroom.name, t)}
								</option>
							{/each}
						</select>
						{#if hasSubmissions}
							<div class="text-xs text-[#647084] dark:text-gray-400">
								{$i18n.t('The classroom is locked after the first submission.')}
							</div>
						{/if}
					{/if}
				</div>

				<!-- 作业标题 -->
				<div class="space-y-1.5">
					<label for="assignment-title-input" class={RW_LABEL}>{$i18n.t('Assignment title')}</label>
					<input id="assignment-title-input" bind:value={draft.title} class="w-full {RW_FIELD}" />
				</div>

				<!-- 作业说明 -->
				<div class="space-y-1.5">
					<label for="assignment-desc-input" class={RW_LABEL}>
						{$i18n.t('Assignment description')}
					</label>
					<textarea
						id="assignment-desc-input"
						bind:value={draft.description}
						class="min-h-24 w-full leading-relaxed {RW_FIELD}"
					></textarea>
					<p class="text-xs text-[#647084] dark:text-gray-400">
						{$i18n.t('填写本次题目、材料范围及完成要求；具体辅导方式见 AI 辅导设置或说明。')}
					</p>
				</div>

				<!-- 轻量内联 AI 辅导说明条（替代原本占整屏的大卡片） -->
				{#if shownTeaching && draft.taskMode !== 'revise_argument'}
					<details class="{RW_WARM_STRIP} px-3.5 py-2 text-xs">
						<summary
							class="flex cursor-pointer list-none items-center justify-between gap-2 font-medium text-[#20406A] dark:text-sky-300"
						>
							<span class="flex flex-wrap items-center gap-2">
								<span>{$i18n.t('AI 辅导说明')} · v{shownTeaching.version}</span>
								<span class="font-normal text-[#647084] dark:text-gray-400">
									{$i18n.t('学生可按需讨论、修改与复看，并自主结束提交，无需 AI 认可。')}
								</span>
							</span>
							<span class="shrink-0 underline underline-offset-4">{$i18n.t('查看辅导方式')}</span>
						</summary>
						<p
							class="mt-2 whitespace-pre-wrap border-t border-[#E5DEC9] pt-2 leading-relaxed text-[#253448] dark:border-gray-700 dark:text-gray-300"
						>
							{shownTeaching.prompt}
						</p>
					</details>
				{/if}
			</section>

			<!-- 2 · 评分 -->
			<section id="assignment-scoring" class="grid min-w-0 grid-cols-1 scroll-mt-4 gap-3.5 p-5">
				<div class="flex flex-wrap items-baseline justify-between gap-2">
					<div class="flex items-center gap-2">
						<span class={RW_SECTION_BADGE}>2</span>
						<h2 class="text-sm font-semibold text-[#253448] dark:text-gray-100">
							{$i18n.t('Scoring')}
						</h2>
					</div>
					<p class="text-xs text-[#647084] dark:text-gray-400">
						{$i18n.t('评分设置用于教师评阅，AI 按本作业类型的教学规则辅导。')}
					</p>
				</div>
				{#if hasSubmissions}
					<p class="text-xs text-amber-700 dark:text-amber-400">
						{$i18n.t('新评分设置适用于尚未批改的提交；已发布成绩保留原评分标准。')}
					</p>
				{/if}

				<div class="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_11rem]">
					<label class="space-y-1">
						<span class={RW_LABEL}>{$i18n.t('评分方式')}</span>
						<select bind:value={draft.scoringMode} class="w-full {RW_FIELD}">
							<option value="dimensions">{$i18n.t('按维度评分')}</option>
							<option value="total">{$i18n.t('仅总分与总评')}</option>
						</select>
					</label>
					<label class="space-y-1">
						<span class={RW_LABEL}>{$i18n.t('Maximum Score')}</span>
						<input
							bind:value={draft.scoreMax}
							type="number"
							min="1"
							step="1"
							required
							class="w-full tabular-nums {RW_FIELD}"
						/>
					</label>
				</div>

				{#if draft.scoringMode === 'dimensions'}
					<RubricCriteriaEditor bind:criteria={draft.rubricCriteria} scoreMax={draft.scoreMax} />
				{/if}
			</section>

			<!-- 3 · 素材与识图 / AI 辅导与试读 -->
			{#if showAiSection}
				<section id="assignment-ai" class="scroll-mt-4 p-5">
					<button
						type="button"
						class="flex w-full items-start justify-between gap-4 text-left"
						aria-expanded={aiOpen}
						aria-controls="assignment-ai-content"
						on:click={() => (aiOpen = !aiOpen)}
					>
						<div>
							<h2
								class="flex items-center gap-2 text-sm font-semibold text-[#253448] dark:text-gray-100"
							>
								<span class={RW_SECTION_BADGE} aria-hidden="true">3</span>
								<span class="sr-only">3 · </span>
								<span>{$i18n.t(aiSectionLabel)}</span>
							</h2>
							{#if !aiOpen}
								<div class="mt-1 pl-7 text-xs text-[#647084] dark:text-gray-400">{aiSummary}</div>
							{/if}
						</div>
						<span
							class="flex shrink-0 items-center gap-1.5 text-xs font-medium text-[#647084] dark:text-gray-400"
						>
							{aiOpen ? $i18n.t('Collapse') : $i18n.t('Expand')}
							<DisclosureChevron open={aiOpen} />
						</span>
					</button>
					<div id="assignment-ai-content" use:disclosure={aiOpen}>
						<div class="grid gap-4 pt-4">
							<AssignmentImageReadingSettings
								bind:enabled={draft.imageReadingEnabled}
								bind:photoEnabled={draft.photoTranscriptionEnabled}
								{photoTranscriptionModel}
								platformModel={imageParsingModel}
							/>
							{#if coachingEnabled}
								<CoachingStyleSelector bind:value={draft.coachingStyle} />
							{/if}
							{#if thinkingDelegated && thinkingPolicy}
								<AssignmentThinkingSettings
									control={thinkingPolicy.control}
									adminDefault={thinkingPolicy.default}
									bind:value={draft.thinking}
									bind:studentsChoose={draft.studentsChooseThinking}
								/>
							{/if}
							{#if hasReaderCheck}
								<ChallengeSettings
									criteria={draft.rubricCriteria}
									bind:enabled={draft.challengeEnabled}
									bind:rounds={draft.challengeRounds}
									bind:focusKeys={draft.challengeFocusKeys}
								/>
							{/if}
						</div>
					</div>
				</section>
			{/if}

			<!-- 4 · 提交前反思 -->
			<section id="assignment-reflection" class="scroll-mt-4 p-5">
				<button
					type="button"
					class="flex w-full items-start justify-between gap-4 text-left"
					aria-expanded={reflectionOpen}
					aria-controls="assignment-reflection-content"
					on:click={() => (reflectionOpen = !reflectionOpen)}
				>
					<div>
						<h2
							class="flex items-center gap-2 text-sm font-semibold text-[#253448] dark:text-gray-100"
						>
							<span class={RW_SECTION_BADGE} aria-hidden="true">{showAiSection ? 4 : 3}</span>
							<span class="sr-only">{showAiSection ? 4 : 3} · </span>
							<span>{$i18n.t('Reflection Before Submitting')}</span>
						</h2>
						{#if !reflectionOpen}
							<div class="mt-1 pl-7 text-xs text-[#647084] dark:text-gray-400">
								{reflectionSummary}
							</div>
							{#if reflectionNotice}
								<div class="mt-0.5 pl-7 text-xs text-gray-400">{reflectionNotice}</div>
							{/if}
						{/if}
					</div>
					<span
						class="flex shrink-0 items-center gap-1.5 text-xs font-medium text-[#647084] dark:text-gray-400"
					>
						{reflectionOpen ? $i18n.t('Collapse') : $i18n.t('Expand')}
						<DisclosureChevron open={reflectionOpen} />
					</span>
				</button>
				<div id="assignment-reflection-content" use:disclosure={reflectionOpen}>
					<div class="pt-4">
						<ReflectionQuestionsEditor
							bind:questions={draft.reflectionQuestions}
							questionSets={reflectionQuestionSets}
							notice={reflectionNotice}
							taskMode={draft.taskMode}
							defaultQuestions={teachingConfigs[draft.taskMode]?.reflection_questions ?? null}
							{currentAssignmentId}
							{hasSubmissions}
						/>
					</div>
				</div>
			</section>
		</div>

		<slot name="footer" />
	</div>

	{#if !embedded}
		<aside class="min-w-0 space-y-3 lg:sticky lg:top-4">
			<div class="{RW_PAPER_SHEET} p-3.5">
				<div
					class="mb-2 px-1 text-[11px] font-semibold uppercase tracking-wider text-[#647084] dark:text-gray-400"
				>
					{$i18n.t('Sections')}
				</div>
				<AuthoringSectionNav {sections} on:select={(e) => openSection(e.detail)} />
			</div>
			<slot name="rail" />
		</aside>
	{/if}
</div>

<ConfirmDialog bind:this={confirmation} />
