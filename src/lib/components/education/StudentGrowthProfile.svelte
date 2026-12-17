<script lang="ts">
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	let confirmation: ConfirmDialog;
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import { disclosureSlide } from '$lib/utils/disclosure';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { createEventDispatcher, getContext } from 'svelte';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';
	import { config } from '$lib/stores';

	import EduBadge from './EduBadge.svelte';
	import EduButton from './EduButton.svelte';
	import { EDU_FILTER_FIELD_CLASS } from './styles';
	import { RW_FILTER_FIELD, RW_LINK, RW_PAPER_SHEET, RW_SUBCARD } from './authoring-styles';
	import EduCard from './EduCard.svelte';
	import EduEmpty from './EduEmpty.svelte';
	import EduStatCard from './EduStatCard.svelte';
	import TeacherStatStrip, { type TeacherStatItem } from './TeacherStatStrip.svelte';
	import EduTile from './EduTile.svelte';
	import EduTrendChart from './EduTrendChart.svelte';
	import EduTrendStat from './EduTrendStat.svelte';
	import type {
		ProfileMetricKey,
		StudentProfile,
		StudentProfileFilters,
		StudentProfileInsight,
		StudentProfileInsightParams,
		TeacherStudentProfile
	} from '$lib/apis/education/types';
	import {
		createGrowthGoal,
		createTeacherStudentNote,
		deleteTeacherStudentNote,
		updateGrowthGoal,
		updateTeacherStudentNote
	} from '$lib/apis/education';
	import { buildRubricDimensions, rubricDimensionSignature } from '$lib/utils/growth-profile';
	import {
		formatDuration,
		formatEpoch,
		formatEpochDate,
		formatRatioPercent,
		formatShortDate,
		getReviewStatusLabel,
		resolveErrorMessage
	} from '$lib/utils/education';

	// 教师端与学生端共用同一份画像视图：同一套指标、同一套解释，
	// 只有「能不能点进某次提交」不同。教师看到的和学生看到的必须一致，
	// 否则老师没法拿着这页跟学生讲。
	export let profile: StudentProfile | TeacherStudentProfile | null;
	export let variant: 'teacher' | 'student' = 'teacher';
	export let filters: StudentProfileFilters = {};
	// 教师端当前所在班级。画像跟着学生走，会带上换班前在原班交的作业；
	// 那些提交留在原班、归原班老师批改，这里只展示不给入口。
	export let reviewClassroomId: string | null = null;

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);
	const dispatch = createEventDispatcher<{
		open: { submissionId: string };
		filter: StudentProfileFilters;
	}>();

	$: cardVariant = (variant === 'teacher' ? 'paper' : 'default') as 'default' | 'paper';
	$: filterFieldClass = variant === 'teacher' ? RW_FILTER_FIELD : EDU_FILTER_FIELD_CLASS;
	$: overviewStatItems = profile
		? ((profile.filters_applied
				? [
						{ label: 'Visible Data Points', value: profile.filtered_summary.point_count },
						{ label: 'Visible Assignments', value: profile.filtered_summary.assignment_count },
						{ label: 'Reviewed Points', value: profile.filtered_summary.reviewed_point_count },
						{
							label: 'Filtered Average Score (%)',
							value:
								profile.filtered_summary.average_score_percent != null
									? `${profile.filtered_summary.average_score_percent}%`
									: '—'
						}
					]
				: [
						{ label: 'Assignments', value: profile.portfolio_summary.assignment_count },
						{ label: 'Submitted', value: profile.portfolio_summary.submitted_count },
						{ label: 'Unsubmitted', value: profile.portfolio_summary.unsubmitted_count },
						{ label: 'Reviewed', value: profile.portfolio_summary.reviewed_count },
						{
							label: 'Average Score (%)',
							value:
								profile.portfolio_summary.average_score_percent != null
									? `${profile.portfolio_summary.average_score_percent}%`
									: '—'
						}
					]) satisfies TeacherStatItem[])
		: [];

	type Section = 'overview' | 'output' | 'process' | 'ai' | 'rounds' | 'assignments';
	let activeSection: Section = 'overview';
	let startDate = filters.start_at
		? new Date(filters.start_at * 1000).toISOString().slice(0, 10)
		: '';
	let endDate = filters.end_at ? new Date(filters.end_at * 1000).toISOString().slice(0, 10) : '';
	let assignmentFilter = filters.assignment_id ?? '';
	let roundFilter = filters.round_no ? `${filters.round_no}` : '';
	let showMoreFilters = Boolean(assignmentFilter || roundFilter);
	let metricVersionFilter = filters.metric_version ?? '';
	let assignmentOptions: StudentProfile['assignments'] = [];
	let roundOptions: number[] = [];
	let goalText = '';
	let goalTargetDate = '';
	let goalClassroomId = '';
	let noteContent = '';
	let savingGoal = false;
	let savingNote = false;
	let editingNoteId = '';
	let editingNoteContent = '';
	type CompletenessItem = {
		label: string;
		status: 'complete' | 'missing' | 'pending' | 'not_applicable';
	};

	const sections: Array<{ key: Section; label: string }> = [
		{ key: 'overview', label: 'Overview' },
		{ key: 'output', label: 'Output' },
		{ key: 'process', label: 'Writing Process' },
		{ key: 'ai', label: 'AI Collaboration' },
		{ key: 'rounds', label: 'Revision Between Rounds' },
		{ key: 'assignments', label: 'Assignment History' }
	];
	// 「轮次之间的修改」只有退回重交才有数据。管理员关了退回、也没有旧的重交记录时，
	// 这一页永远是空的，不摆出来。
	$: visibleSections = sections.filter(
		(section) =>
			section.key !== 'rounds' ||
			$config?.features?.enable_education_return ||
			(profile?.round_progress?.length ?? 0) > 0
	);

	const STATUS_TONES: Record<string, 'gray' | 'amber' | 'emerald' | 'rose'> = {
		unsubmitted: 'gray',
		pending: 'amber',
		reviewed: 'emerald',
		returned: 'rose'
	};

	// insight 的文案在前端拼，后端只给 code + 参数，避免后端产出自然语言绕开 i18n。
	const INSIGHT_TEXT: Record<
		string,
		(params: StudentProfileInsightParams) => [string, Record<string, unknown>]
	> = {
		not_enough_data: () => ['Not enough submissions yet to show a growth trend.', {}],
		ai_share_changed: (p) => [
			'AI share of the draft changed by {{delta}} points; this is neutral unless read with prompt and reflection quality.',
			{ delta: Math.round((p.delta ?? 0) * 100) }
		],
		round_improvement: (p) => [
			'Scores improved after revision in {{count}} assignment(s), best +{{best}}.',
			{ count: p.count ?? 0, best: p.best_delta ?? 0 }
		],
		round_revision_thin: (p) => [
			'Resubmissions changed less than {{ratio}}% of the text.',
			{ ratio: p.revision_ratio ?? 0 }
		],
		deadline_rush: (p) => [
			'{{ratio}}% of the latest draft was written during the final 24 hours before the deadline or later.',
			{ ratio: Math.round((p.ratio ?? 0) * 100) }
		],
		process_up: (p) => [
			'Writing process investment is trending up (+{{delta}}).',
			{ delta: Math.round(p.delta ?? 0) }
		],
		reflection_thin: (p) => [
			'Reflections are mostly generic (average quality {{score}}/100).',
			{ score: p.average_score ?? 0 }
		],
		ai_revision_productive: (p) => [
			'AI use, reflection, revision depth, and score evidence point in the same productive direction.',
			{}
		],
		ai_use_needs_review: (p) => [
			'High AI share currently coincides with thin reflection and shallow revision without score improvement.',
			{}
		]
	};

	const INSIGHT_TONES = { positive: 'emerald', warning: 'amber', neutral: 'gray' } as const;
	const INSIGHT_ACTION_TEXT: Record<string, string> = {
		complete_more_submissions: 'Next: complete at least three submissions before judging a trend.',
		review_ai_use_pattern:
			'Next: compare AI share with prompt and reflection quality before drawing a conclusion.',
		reuse_successful_revision:
			'Next: reuse the revision method that produced the strongest score improvement.',
		revise_feedback_deeply:
			'Next: make one structural or evidence-level revision before resubmitting.',
		start_next_assignment_earlier:
			'Next: create the outline at least two days before the deadline.',
		keep_current_process: 'Next: keep the current revision and pacing routine.',
		add_specific_reflection_evidence:
			'Next: name the exact change, location, reason, and next step.',
		repeat_productive_ai_revision:
			'Next: repeat this pattern—question, rewrite, reflect, and verify the result against the rubric.',
		reduce_ai_share_and_deepen_revision:
			'Next: reduce generated text in one section and rebuild it through deeper revision and evidence.'
	};

	const renderInsight = (insight: StudentProfileInsight) => {
		const builder = INSIGHT_TEXT[insight.code];
		if (!builder) return insight.code;
		const [key, params] = builder(insight.params ?? {});
		return t(key, params);
	};

	$: timeline = profile?.timeline ?? [];
	$: crossTimeline = profile?.cross_assignment_timeline ?? [];
	$: labels = crossTimeline.map(
		(point) =>
			`${point.assignment_title} · ${t('Round {{round}}', { round: point.round_no })} · ${formatShortDate(point.submitted_at)}`
	);
	$: axisLabels = crossTimeline.map((point) => formatShortDate(point.submitted_at));
	$: trends = Object.fromEntries((profile?.trends ?? []).map((trend) => [trend.key, trend]));
	$: latest = crossTimeline.at(-1) ?? timeline.at(-1) ?? null;
	// 只统计真的做过试读的轮次，没开试读的轮次不进分母。
	$: challengeRounds = (crossTimeline.length ? crossTimeline : timeline).filter(
		(point) => point.challenge_status != null
	);
	$: challengeCompletedCount = challengeRounds.filter(
		(point) => point.challenge_status === 'completed'
	).length;
	$: challengeSkippedCount = challengeRounds.filter(
		(point) => point.challenge_status === 'skipped'
	).length;
	$: challengeRevisedCount = challengeRounds.filter(
		(point) => point.challenge_revised === true
	).length;
	$: completenessItems = latest
		? ([
				{ label: 'Version data', status: latest.data_completeness.version_data },
				{
					label: 'Editing operations',
					status: latest.data_completeness.editor_operations
				},
				{ label: 'Source tracking', status: latest.data_completeness.source_tracking },
				{ label: 'Comparable score', status: latest.data_completeness.scoring }
			] satisfies CompletenessItem[])
		: [];
	$: if ((profile?.assignments?.length ?? 0) > assignmentOptions.length) {
		assignmentOptions = profile?.assignments ?? [];
	}
	$: if (profile && !metricVersionFilter) metricVersionFilter = profile.metric_version;
	$: if (profile?.timeline) {
		roundOptions = Array.from(
			new Set([...roundOptions, ...profile.timeline.map((point) => point.round_no)])
		).sort((left, right) => left - right);
	}
	$: teacherNotes = profile && 'teacher_notes' in profile ? profile.teacher_notes : [];

	$: classroomByAssignment = Object.fromEntries(
		(profile?.assignments ?? []).map((item) => [item.assignment.id, item.assignment.classroom_id])
	);
	$: assignmentBySubmission = Object.fromEntries(
		[...(profile?.timeline ?? []), ...(profile?.cross_assignment_timeline ?? [])].map((point) => [
			point.submission_id,
			point.assignment_id
		])
	);
	$: canOpenAssignment = (assignmentId: string | undefined) =>
		reviewClassroomId === null ||
		(assignmentId !== undefined && classroomByAssignment[assignmentId] === reviewClassroomId);

	// rubric 各维度直接从时间线上取，未评的那次留空，折线自然断开。
	$: rubricCriteriaByAssignment = Object.fromEntries(
		(profile?.assignments ?? []).map((item) => [
			item.assignment.id,
			Object.fromEntries(
				(item.assignment.rubric_schema?.criteria ?? []).map((criterion) => [
					criterion.key,
					criterion
				])
			)
		])
	);
	$: rubricDimensions = buildRubricDimensions(crossTimeline, rubricCriteriaByAssignment);
	const RUBRIC_TONES = ['sky', 'emerald', 'violet', 'amber', 'rose'] as const;

	const seriesOf = (
		key: ProfileMetricKey,
		label: string,
		tone: 'sky' | 'emerald' | 'amber' | 'rose' | 'violet' | 'gray',
		mapper: (value: number) => number = (value) => value
	) => ({
		key,
		label: t(label),
		tone,
		values: crossTimeline.map((point) => {
			const value = point[key];
			return typeof value === 'number' ? mapper(value) : null;
		})
	});

	const trendOf = (key: ProfileMetricKey) => trends[key] ?? null;
	const roundValue = (value: number | null) => (value == null ? null : Math.round(value));
	const formatLeadTime = (value: number | null) => {
		if (value == null) return '—';
		if (value === 0) return t('At due time');
		return value >= 0
			? t('{{duration}} before due', { duration: formatDuration(value, t) })
			: t('{{duration}} after due', { duration: formatDuration(Math.abs(value), t) });
	};

	const dateToSeconds = (value: string, endOfDay = false) => {
		if (!value) return undefined;
		const suffix = endOfDay ? 'T23:59:59' : 'T00:00:00';
		return Math.floor(new Date(`${value}${suffix}`).getTime() / 1000);
	};

	const applyFilters = () => {
		dispatch('filter', {
			start_at: dateToSeconds(startDate),
			end_at: dateToSeconds(endDate, true),
			assignment_id: assignmentFilter || undefined,
			round_no: roundFilter ? Number(roundFilter) : undefined,
			metric_version: metricVersionFilter || undefined,
			limit: filters.limit ?? 200,
			offset: 0
		});
	};

	const clearFilters = () => {
		startDate = '';
		endDate = '';
		assignmentFilter = '';
		roundFilter = '';
		metricVersionFilter = '';
		dispatch('filter', {});
	};

	const goToOffset = (offset: number) => {
		dispatch('filter', {
			start_at: dateToSeconds(startDate),
			end_at: dateToSeconds(endDate, true),
			assignment_id: assignmentFilter || undefined,
			round_no: roundFilter ? Number(roundFilter) : undefined,
			metric_version: metricVersionFilter || undefined,
			limit: profile?.timeline_pagination.limit ?? 200,
			offset: Math.max(offset, 0)
		});
	};

	const addGoal = async () => {
		if (!profile || goalText.trim().length < 5 || savingGoal) return;
		savingGoal = true;
		try {
			const goal = await createGrowthGoal(localStorage.token, {
				goal_text: goalText.trim(),
				classroom_id:
					goalClassroomId ||
					(profile.classrooms.length === 1 ? profile.classrooms[0].id : undefined),
				target_at: dateToSeconds(goalTargetDate, true)
			});
			profile.growth_goals = [goal, ...profile.growth_goals];
			profile = profile;
			goalText = '';
			goalTargetDate = '';
			goalClassroomId = '';
			toast.success(t('Growth goal added'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			savingGoal = false;
		}
	};

	const toggleGoal = async (goalId: string, completed: boolean) => {
		if (!profile) return;
		try {
			const updated = await updateGrowthGoal(localStorage.token, goalId, {
				status: completed ? 'active' : 'completed'
			});
			profile.growth_goals = profile.growth_goals.map((goal) =>
				goal.id === goalId ? updated : goal
			);
			profile = profile;
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	const addTeacherNote = async () => {
		if (!profile || noteContent.trim().length < 2 || savingNote || !profile.classrooms[0]) return;
		savingNote = true;
		try {
			const note = await createTeacherStudentNote(
				localStorage.token,
				profile.classrooms[0].id,
				profile.student_id,
				{ content: noteContent.trim() }
			);
			if ('teacher_notes' in profile) {
				profile.teacher_notes = [note, ...profile.teacher_notes];
			}
			profile = profile;
			noteContent = '';
			toast.success(t('Teacher note added'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			savingNote = false;
		}
	};

	const removeTeacherNote = async (noteId: string) => {
		if (!profile) return;
		if (
			!(await confirmation.ask({
				title: t('Delete this private teacher note?'),
				message: t('This action cannot be undone.'),
				confirmLabel: t('Delete'),
				variant: 'danger'
			}))
		)
			return;
		try {
			await deleteTeacherStudentNote(localStorage.token, noteId);
			if ('teacher_notes' in profile) {
				profile.teacher_notes = profile.teacher_notes.filter((note) => note.id !== noteId);
			}
			profile = profile;
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	const startEditingNote = (noteId: string, content: string) => {
		editingNoteId = noteId;
		editingNoteContent = content;
	};

	const cancelEditingNote = () => {
		editingNoteId = '';
		editingNoteContent = '';
	};

	const saveTeacherNote = async () => {
		if (!profile || !editingNoteId || editingNoteContent.trim().length < 2) return;
		try {
			const updated = await updateTeacherStudentNote(localStorage.token, editingNoteId, {
				content: editingNoteContent.trim()
			});
			if ('teacher_notes' in profile) {
				profile.teacher_notes = profile.teacher_notes.map((note) =>
					note.id === updated.id ? updated : note
				);
			}
			profile = profile;
			cancelEditingNote();
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};
</script>

{#if !profile}
	<EduEmpty>{$i18n.t('No profile data yet.')}</EduEmpty>
{:else}
	<div class={variant === 'teacher' ? 'space-y-5' : 'space-y-8'}>
		<div class={variant === 'teacher' ? `${RW_PAPER_SHEET} space-y-3 p-3.5` : 'space-y-3'}>
			<nav
				class="flex gap-1 overflow-x-auto border-b {variant === 'teacher'
					? 'border-[#E5EAF0] dark:border-gray-800'
					: 'border-gray-200 dark:border-gray-800'} pb-px"
				aria-label={$i18n.t('Growth profile sections')}
			>
				{#each visibleSections as section}
					<button
						type="button"
						class="shrink-0 rounded-t-lg px-3 py-2 text-sm font-medium transition {activeSection ===
						section.key
							? variant === 'teacher'
								? 'border-b-2 border-[#20406A] bg-[#F7F3EA]/70 text-[#20406A] dark:border-sky-400 dark:bg-gray-800 dark:text-sky-300'
								: 'bg-gray-100 text-gray-900 dark:bg-gray-800 dark:text-white'
							: variant === 'teacher'
								? 'text-[#647084] hover:text-[#20406A] dark:text-gray-400 dark:hover:text-white'
								: 'text-gray-500 hover:text-gray-900 dark:text-gray-400 dark:hover:text-white'}"
						aria-pressed={activeSection === section.key}
						on:click={() => (activeSection = section.key)}
					>
						{$i18n.t(section.label)}
					</button>
				{/each}
			</nav>
			<!--
			筛选放在分区标签下面、就近作用于内容;改了就生效,不再要点「应用」。
			指标版本对大多数人只有一个,只有真出现多个版本时才露出来。
		-->
			<!-- 默认只露时间范围;按作业/轮次/指标版本筛是少数情况,收进「更多筛选」 -->
			<div class="flex flex-wrap items-center gap-2 text-xs text-gray-600 dark:text-gray-300">
				<div class="flex items-center gap-1.5">
					<span>{$i18n.t('Date range')}</span>
					<input
						class={filterFieldClass}
						type="date"
						aria-label={$i18n.t('Start date')}
						bind:value={startDate}
						on:change={applyFilters}
					/>
					<span class="text-gray-400">–</span>
					<input
						class={filterFieldClass}
						type="date"
						aria-label={$i18n.t('End date')}
						bind:value={endDate}
						on:change={applyFilters}
					/>
				</div>
				<button
					type="button"
					class="rounded-lg px-3 py-1.5 transition hover:bg-gray-100 dark:hover:bg-gray-800 {showMoreFilters ||
					assignmentFilter ||
					roundFilter
						? 'font-medium text-[#20406A] dark:text-gray-100'
						: ''}"
					aria-expanded={showMoreFilters}
					on:click={() => (showMoreFilters = !showMoreFilters)}
				>
					{$i18n.t('More filters')}{#if assignmentFilter || roundFilter}
						·
						{[assignmentFilter, roundFilter].filter(Boolean).length}{/if}
					<span class="ml-1 inline-flex align-middle"
						><DisclosureChevron open={showMoreFilters} /></span
					></button
				>
				{#if startDate || endDate || assignmentFilter || roundFilter || (variant === 'teacher' && metricVersionFilter !== profile.active_metric_version)}
					{#if variant === 'teacher'}
						<button type="button" class={RW_LINK} on:click={clearFilters}>
							{$i18n.t('Clear')}
						</button>
					{:else}
						<EduButton variant="link" on:click={clearFilters}>{$i18n.t('Clear')}</EduButton>
					{/if}
				{/if}
			</div>
			{#if showMoreFilters}
				<div transition:disclosureSlide>
					<div class="flex flex-wrap items-center gap-2 text-xs text-gray-600 dark:text-gray-300">
						<select
							class="max-w-56 {filterFieldClass}"
							aria-label={$i18n.t('Assignment')}
							bind:value={assignmentFilter}
							on:change={applyFilters}
						>
							<option value="">{$i18n.t('All Assignments')}</option>
							{#each assignmentOptions as item}
								<option value={item.assignment.id}>{item.assignment.title}</option>
							{/each}
						</select>
						<select
							class={filterFieldClass}
							aria-label={$i18n.t('Round')}
							bind:value={roundFilter}
							on:change={applyFilters}
						>
							<option value="">{$i18n.t('All rounds')}</option>
							{#each roundOptions as round}
								<option value={round}>{$i18n.t('Round {{round}}', { round })}</option>
							{/each}
						</select>
						<!-- 指标版本是给教师/开发核对口径用的,学生端不出现 -->
						{#if variant === 'teacher' && profile.available_metric_versions.length > 1}
							<select
								class={filterFieldClass}
								aria-label={$i18n.t('Metric version')}
								bind:value={metricVersionFilter}
								on:change={applyFilters}
							>
								{#each profile.available_metric_versions as version}
									<option value={version}
										>{version} · {$i18n.t(
											version === profile.active_metric_version ? 'Current' : 'Historical'
										)}</option
									>
								{/each}
							</select>
						{/if}
					</div>
				</div>
			{/if}
			{#if profile.timeline_pagination.total > profile.timeline_pagination.limit}
				<div class="flex flex-wrap items-center justify-end gap-2 text-xs text-gray-500">
					<span>
						{profile.timeline_pagination.offset + 1}–{Math.min(
							profile.timeline_pagination.offset + profile.timeline_pagination.limit,
							profile.timeline_pagination.total
						)} / {profile.timeline_pagination.total}
					</span>
					<EduButton
						size="sm"
						disabled={profile.timeline_pagination.offset === 0}
						on:click={() =>
							goToOffset(profile.timeline_pagination.offset - profile.timeline_pagination.limit)}
					>
						{$i18n.t('Previous')}
					</EduButton>
					<EduButton
						size="sm"
						disabled={profile.timeline_pagination.offset + profile.timeline_pagination.limit >=
							profile.timeline_pagination.total}
						on:click={() =>
							goToOffset(profile.timeline_pagination.offset + profile.timeline_pagination.limit)}
					>
						{$i18n.t('Next')}
					</EduButton>
				</div>
			{/if}
		</div>

		{#if activeSection === 'overview'}
			{#if variant === 'teacher'}
				<TeacherStatStrip items={overviewStatItems} />
			{:else if profile.filters_applied}
				<div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
					<EduStatCard label="Visible Data Points" value={profile.filtered_summary.point_count} />
					<EduStatCard
						label="Visible Assignments"
						value={profile.filtered_summary.assignment_count}
					/>
					<EduStatCard
						label="Reviewed Points"
						value={profile.filtered_summary.reviewed_point_count}
					/>
					<EduStatCard
						label="Filtered Average Score (%)"
						value={profile.filtered_summary.average_score_percent != null
							? `${profile.filtered_summary.average_score_percent}%`
							: '—'}
					/>
				</div>
			{:else}
				<div class="grid gap-4 md:grid-cols-5">
					<EduStatCard label="Assignments" value={profile.portfolio_summary.assignment_count} />
					<EduStatCard label="Submitted" value={profile.portfolio_summary.submitted_count} />
					<EduStatCard label="Unsubmitted" value={profile.portfolio_summary.unsubmitted_count} />
					<EduStatCard label="Reviewed" value={profile.portfolio_summary.reviewed_count} />
					<EduStatCard
						label="Average Score (%)"
						value={profile.portfolio_summary.average_score_percent != null
							? `${profile.portfolio_summary.average_score_percent}%`
							: '—'}
					/>
				</div>
			{/if}
			{#if variant === 'teacher' && profile.excluded_snapshot_count > 0}
				<div class="mt-2 text-xs text-amber-600 dark:text-amber-400">
					{$i18n.t('{{count}} data point(s) use another metric version and are excluded.', {
						count: profile.excluded_snapshot_count
					})}
				</div>
			{/if}

			{#if profile.insights?.length}
				<EduCard variant={cardVariant}>
					<div class="mb-3 flex flex-wrap items-center justify-between gap-2">
						<div class="text-sm font-semibold">{$i18n.t('What the data shows')}</div>
						{#if variant === 'teacher'}
							<span class="text-xs text-gray-500">insight {profile.insight_version}</span>
						{/if}
					</div>
					<ul class="space-y-2">
						{#each profile.insights as insight}
							<li class="flex items-start gap-2.5 text-sm">
								<EduBadge tone={INSIGHT_TONES[insight.tone] ?? 'gray'} soft class="mt-0.5 shrink-0">
									{$i18n.t(
										insight.tone === 'positive'
											? 'Progress'
											: insight.tone === 'warning'
												? 'Watch'
												: 'Info'
									)}
								</EduBadge>
								<div class="min-w-0 flex-1">
									<div class="text-gray-700 dark:text-gray-300">{renderInsight(insight)}</div>
									<!-- 样本数/置信度/优先级是给教师判断这条结论靠不靠谱的,学生看到只会困惑 -->
									{#if variant === 'teacher'}
										<div
											class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-gray-500 dark:text-gray-400"
										>
											<span>{$i18n.t('Samples')}: {insight.sample_count}</span>
											<span
												>{$i18n.t('Data completeness')}: {Math.round(
													insight.data_completeness * 100
												)}%</span
											>
											<span>{$i18n.t('Confidence')}: {Math.round(insight.confidence * 100)}%</span>
											<span>{$i18n.t('Priority')}: {insight.priority_score.toFixed(2)}</span>
										</div>
									{/if}
									{#if insight.action_code && INSIGHT_ACTION_TEXT[insight.action_code]}
										<div class="mt-1 text-xs text-gray-500 dark:text-gray-400">
											{$i18n.t(INSIGHT_ACTION_TEXT[insight.action_code])}
										</div>
									{/if}
									{#if variant === 'teacher' && insight.submission_id && canOpenAssignment(assignmentBySubmission[insight.submission_id])}
										<EduButton
											size="sm"
											class="mt-2"
											on:click={() => dispatch('open', { submissionId: insight.submission_id })}
										>
											{$i18n.t('View evidence')}
										</EduButton>
									{/if}
								</div>
							</li>
						{/each}
					</ul>
				</EduCard>
			{/if}

			<EduCard variant={cardVariant}>
				<div class="mb-3 flex flex-wrap items-center justify-between gap-2">
					<div class="text-sm font-semibold">{$i18n.t('Growth goals')}</div>
					{#if profile.data_completeness.overall_ratio != null}
						<EduBadge>
							{$i18n.t('Overall data completeness')}: {Math.round(
								profile.data_completeness.overall_ratio * 100
							)}%
						</EduBadge>
					{/if}
				</div>
				{#if variant === 'student'}
					<div class="mb-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-[minmax(0,1fr)_auto_auto_auto]">
						<input
							class="min-w-0 rounded-lg border border-gray-200 bg-transparent px-3 py-2 text-sm dark:border-gray-700"
							bind:value={goalText}
							maxlength="500"
							placeholder={$i18n.t('Example: create an outline two days before the next deadline')}
						/>
						{#if profile.classrooms.length > 1}
							<select
								class="rounded-lg border border-gray-200 bg-transparent px-3 py-2 text-sm dark:border-gray-700"
								bind:value={goalClassroomId}
								aria-label={$i18n.t('Goal classroom')}
							>
								<option value="">{$i18n.t('All classes')}</option>
								{#each profile.classrooms as classroom}
									<option value={classroom.id}>{classroom.name}</option>
								{/each}
							</select>
						{/if}
						<input
							class="rounded-lg border border-gray-200 bg-transparent px-3 py-2 text-sm dark:border-gray-700"
							type="date"
							aria-label={$i18n.t('Target date')}
							bind:value={goalTargetDate}
						/>
						<EduButton
							variant="primary"
							disabled={savingGoal || goalText.trim().length < 5}
							on:click={addGoal}
						>
							{$i18n.t('Add goal')}
						</EduButton>
					</div>
				{/if}
				{#if profile.growth_goals.length}
					<div class="space-y-2">
						{#each profile.growth_goals as goal}
							<div
								class="flex flex-col gap-2 rounded-lg border border-gray-200 px-3 py-2 sm:flex-row sm:items-center sm:justify-between dark:border-gray-800"
							>
								<div class:line-through={goal.status === 'completed'} class="text-sm">
									{goal.goal_text}
									{#if goal.target_at}
										<span class="ml-2 text-xs text-gray-500">{formatEpochDate(goal.target_at)}</span
										>
									{/if}
								</div>
								{#if variant === 'student'}
									<EduButton
										size="sm"
										on:click={() => toggleGoal(goal.id, goal.status === 'completed')}
									>
										{$i18n.t(goal.status === 'completed' ? 'Reopen' : 'Complete goal')}
									</EduButton>
								{:else}
									<EduBadge tone={goal.status === 'completed' ? 'emerald' : 'gray'}>
										{$i18n.t(goal.status === 'completed' ? 'Completed' : 'Active')}
									</EduBadge>
								{/if}
							</div>
						{/each}
					</div>
				{:else}
					<EduEmpty>{$i18n.t('No growth goals yet.')}</EduEmpty>
				{/if}
			</EduCard>

			{#if variant === 'teacher'}
				<EduCard variant="paper">
					<div class="mb-3 text-sm font-semibold">
						{$i18n.t('Teacher observations and coaching notes')}
					</div>
					<div class="mb-4 flex flex-col gap-2 sm:flex-row">
						<textarea
							class="min-h-20 flex-1 rounded-lg border border-gray-200 bg-transparent px-3 py-2 text-sm dark:border-gray-700"
							bind:value={noteContent}
							maxlength="2000"
							placeholder={$i18n.t('Record an observation or coaching follow-up')}
						></textarea>
						<EduButton
							variant="primary"
							disabled={savingNote || noteContent.trim().length < 2}
							on:click={addTeacherNote}
						>
							{$i18n.t('Add note')}
						</EduButton>
					</div>
					{#if teacherNotes.length}
						<div class="space-y-2">
							{#each teacherNotes as note}
								<div
									class="flex items-start justify-between gap-3 rounded-lg border border-gray-200 px-3 py-2 dark:border-gray-800"
								>
									<div class="min-w-0 flex-1">
										{#if editingNoteId === note.id}
											<textarea
												class="min-h-20 w-full rounded-lg border border-gray-200 bg-transparent px-3 py-2 text-sm dark:border-gray-700"
												bind:value={editingNoteContent}
												maxlength="2000"
											></textarea>
										{:else}
											<div class="whitespace-pre-wrap text-sm">{note.content}</div>
										{/if}
										<div class="mt-1 text-xs text-gray-500">
											{formatEpoch(note.observed_at)}
											{#if note.edited_at}
												· {$i18n.t('Edited')}{/if}
										</div>
									</div>
									<div class="flex shrink-0 flex-wrap gap-1">
										{#if editingNoteId === note.id}
											<EduButton
												size="sm"
												variant="primary"
												disabled={editingNoteContent.trim().length < 2}
												on:click={saveTeacherNote}
											>
												{$i18n.t('Save')}
											</EduButton>
											<EduButton size="sm" on:click={cancelEditingNote}
												>{$i18n.t('Cancel')}</EduButton
											>
										{:else}
											<EduButton size="sm" on:click={() => startEditingNote(note.id, note.content)}>
												{$i18n.t('Edit')}
											</EduButton>
											<EduButton
												size="sm"
												variant="danger"
												on:click={() => removeTeacherNote(note.id)}
											>
												{$i18n.t('Delete')}
											</EduButton>
										{/if}
									</div>
								</div>
							{/each}
						</div>
					{:else}
						<EduEmpty>{$i18n.t('No teacher notes yet.')}</EduEmpty>
					{/if}
				</EduCard>
			{/if}

			<!-- 数据完整度与指标/聚合版本是核对口径用的,只给教师 -->
			{#if variant === 'teacher'}
				<EduCard variant="paper">
					<div class="mb-3 flex flex-wrap items-center justify-between gap-2">
						<div class="text-sm font-semibold">{$i18n.t('Latest data completeness')}</div>
						<!-- 指标版本号是核对口径用的内部标识，老师看不懂；只在不是当前口径时提一句，版本号放进悬停提示。 -->
						{#if profile.metric_version !== profile.active_metric_version}
							<span
								class="text-xs text-gray-500"
								title={`metric ${profile.metric_version}${
									profile.aggregate_revision ? ` · aggregate r${profile.aggregate_revision}` : ''
								}`}>{$i18n.t('Historical')}</span
							>
						{/if}
					</div>
					{#if latest}
						<div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
							{#each completenessItems as item}
								<div
									class="rounded-lg border border-gray-200 px-3 py-2 text-xs dark:border-gray-800"
								>
									<div class="font-medium">{$i18n.t(item.label)}</div>
									<div
										class={item.status === 'complete'
											? 'text-emerald-600 dark:text-emerald-400'
											: item.status === 'missing'
												? 'text-amber-600 dark:text-amber-400'
												: 'text-gray-500 dark:text-gray-400'}
									>
										{$i18n.t(
											item.status === 'complete'
												? 'Complete'
												: item.status === 'missing'
													? 'Data missing'
													: item.status === 'pending'
														? 'Pending'
														: 'Not applicable'
										)}
									</div>
								</div>
							{/each}
						</div>
					{:else}
						<EduEmpty>{$i18n.t('No profile data yet.')}</EduEmpty>
					{/if}
				</EduCard>
			{/if}
		{/if}

		<!-- 产出维：分数没有统一满分，所以只呈现原值与变化，不折算成任何指数。 -->
		{#if activeSection === 'output'}
			<EduCard variant={cardVariant}>
				<div class="mb-1 flex flex-wrap items-center gap-2 text-sm font-semibold">
					{$i18n.t('Output')}
					<EduBadge>{$i18n.t('Cross-assignment growth')}</EduBadge>
				</div>
				<div class="mb-5 text-xs text-gray-500 dark:text-gray-400">
					{$i18n.t(
						'Scores are normalized by each assignment maximum before they are compared over time.'
					)}
				</div>

				<div class="mb-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
					<EduTrendStat
						label="Latest Score (%)"
						hint="Teacher score divided by the assignment maximum."
						value={latest?.normalized_score ?? null}
						delta={trendOf('normalized_score')?.delta ?? null}
						direction={trendOf('normalized_score')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => `${Math.round(value)}%`}
					/>
					<EduTrendStat
						label="Draft Length"
						hint="Character count of the submitted draft."
						value={latest?.total_chars ?? null}
						delta={trendOf('total_chars')?.delta ?? null}
						direction={trendOf('total_chars')?.direction ?? null}
						format={(value) => `${Math.round(value)} ${$i18n.t('chars')}`}
					/>
				</div>

				<div class="grid gap-8 lg:grid-cols-2">
					<div>
						<div class="mb-2 text-xs font-medium text-gray-500 dark:text-gray-400">
							{$i18n.t('Normalized Score')}
						</div>
						<EduTrendChart
							{labels}
							{axisLabels}
							min={0}
							max={100}
							series={[seriesOf('normalized_score', 'Normalized Score', 'emerald')]}
							formatValue={(value) => `${Math.round(value)}%`}
						/>
					</div>
					<div>
						<div class="mb-2 text-xs font-medium text-gray-500 dark:text-gray-400">
							{$i18n.t('Draft Length')}
						</div>
						<EduTrendChart
							{labels}
							{axisLabels}
							series={[seriesOf('total_chars', 'Draft Length', 'sky')]}
							formatValue={(value) => `${Math.round(value)} ${$i18n.t('chars')}`}
						/>
					</div>
				</div>

				{#if rubricDimensions.length}
					<div class="mt-8">
						<div class="mb-2 text-xs font-medium text-gray-500 dark:text-gray-400">
							{$i18n.t('Rubric')}
						</div>
						<div class="mb-3 text-xs text-gray-500 dark:text-gray-400">
							{$i18n.t(
								'Each line is one rubric dimension, scored against its own maximum. The line breaks where an assignment does not use that dimension.'
							)}
						</div>
						<EduTrendChart
							{labels}
							{axisLabels}
							min={0}
							max={100}
							series={rubricDimensions.map((dimension, index) => ({
								key: dimension.signature,
								label: dimension.label,
								tone: RUBRIC_TONES[index % RUBRIC_TONES.length],
								values: crossTimeline.map((point) => {
									const criterion =
										rubricCriteriaByAssignment[point.assignment_id]?.[dimension.key];
									const score = point.rubric?.[dimension.key];
									return criterion &&
										rubricDimensionSignature(dimension.key, criterion.label) ===
											dimension.signature &&
										typeof score === 'number'
										? (score / criterion.max_score) * 100
										: null;
								})
							}))}
							formatValue={(value) => `${Math.round(value)}%`}
						/>
					</div>
				{/if}
			</EduCard>
		{/if}

		<!-- 过程维 -->
		{#if activeSection === 'process'}
			<EduCard variant={cardVariant}>
				<div class="mb-1 flex flex-wrap items-center gap-2 text-sm font-semibold">
					{$i18n.t('Writing Process')}
					<EduBadge>{$i18n.t('Cross-assignment growth')}</EduBadge>
				</div>
				<div class="mb-5 text-xs text-gray-500 dark:text-gray-400">
					{$i18n.t('How the draft was built: revisions, time span, and whether it was rushed.')}
				</div>

				<div class="mb-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
					<EduTrendStat
						label="Process Index"
						hint="Average of revision effort, writing span, and pacing. See how it is calculated below."
						value={latest?.process_index ?? null}
						delta={trendOf('process_index')?.delta ?? null}
						direction={trendOf('process_index')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => `${Math.round(value)}`}
					/>
					<EduTrendStat
						label="Revision Depth"
						hint="How much text was deleted or replaced, over how much was written. Version counts are not used: one version is just an autosave."
						value={latest?.revision_depth ?? null}
						delta={trendOf('revision_depth')?.delta ?? null}
						direction={trendOf('revision_depth')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => `${Math.round(value)}`}
					/>
					<EduTrendStat
						label="Active Writing Time"
						hint="Editing activity clustered into blocks; idle gaps are not counted."
						value={latest?.active_writing_seconds ?? null}
						delta={trendOf('active_writing_seconds')?.delta ?? null}
						direction={trendOf('active_writing_seconds')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => formatDuration(value, t)}
					/>
					<EduTrendStat
						label="End-loaded Writing"
						hint="Share of text written in the final tenth of this submission's own writing window."
						value={latest?.end_loaded_ratio ?? null}
						delta={trendOf('end_loaded_ratio')?.delta ?? null}
						direction={trendOf('end_loaded_ratio')?.direction ?? null}
						higherIsBetter="no"
						format={(value) => formatRatioPercent(value)}
					/>
					<EduTrendStat
						label="Deadline-window Writing"
						hint="Share of text written in the final 24 hours before the deadline or later."
						value={latest?.deadline_window_ratio ?? null}
						delta={trendOf('deadline_window_ratio')?.delta ?? null}
						direction={trendOf('deadline_window_ratio')?.direction ?? null}
						higherIsBetter="no"
						format={(value) => formatRatioPercent(value)}
					/>
					<EduTrendStat
						label="Head Start"
						hint="How long before the due time the student first started writing this round."
						value={latest?.lead_time_seconds ?? null}
						format={formatLeadTime}
					/>
				</div>

				<EduTrendChart
					{labels}
					{axisLabels}
					min={0}
					max={100}
					series={[seriesOf('process_index', 'Process Index', 'violet')]}
					formatValue={(value) => `${Math.round(value)}`}
				/>

				<!--
					面对质疑放在过程维，不放在 AI 协作维：质疑读者不是帮手，
					把它并进「AI 协作」会把两个刻意分开的角色又混回去。
					作业没开试读时整块不渲染——那是「不适用」，不是「表现差」。
				-->
				{#if challengeRounds.length > 0}
					<div class="mt-8 border-t border-gray-200 pt-6 dark:border-gray-800">
						<div class="mb-1 text-sm font-semibold">{$i18n.t('Facing challenges')}</div>
						<div class="mb-4 text-xs text-gray-500 dark:text-gray-400">
							{$i18n.t(
								'Only rounds where a reader challenged the draft before submitting are counted here.'
							)}
						</div>
						<div class="grid gap-6 sm:grid-cols-3">
							<EduTrendStat
								label="Rounds with a read-through"
								hint="How many submitted rounds went through the pre-submission read-through."
								value={challengeCompletedCount}
								format={(value) => `${Math.round(value)}`}
							/>
							<EduTrendStat
								label="Answered rounds"
								hint="Share of reader questions answered in the latest read-through."
								value={latest?.challenge_answer_ratio ?? null}
								higherIsBetter="yes"
								format={(value) => `${Math.round(value)}%`}
							/>
							<EduTrendStat
								label="Revised after the read-through"
								hint="Rounds where the draft actually changed after the reader's closing notes."
								value={challengeRevisedCount}
								higherIsBetter="yes"
								format={(value) => `${Math.round(value)}`}
							/>
						</div>
						{#if challengeSkippedCount > 0}
							<div class="mt-3 text-xs text-gray-500 dark:text-gray-400">
								{$i18n.t('Skipped the read-through in {{count}} rounds.', {
									count: challengeSkippedCount
								})}
							</div>
						{/if}
					</div>
				{/if}
			</EduCard>
		{/if}

		<!-- AI 协作维：AI 占比本身不评好坏，看的是怎么问、怎么反思（教师评定）。 -->
		{#if activeSection === 'ai'}
			<EduCard variant={cardVariant}>
				<div class="mb-1 flex flex-wrap items-center gap-2 text-sm font-semibold">
					{$i18n.t('AI Collaboration')}
					<EduBadge>{$i18n.t('Cross-assignment growth')}</EduBadge>
				</div>
				<div class="mb-5 text-xs text-gray-500 dark:text-gray-400">
					{$i18n.t(
						'A high AI share is not good or bad by itself. What matters is how the AI was questioned and reflected on.'
					)}
				</div>

				<div class="mb-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
					<EduTrendStat
						label="Collaboration Index"
						hint="Average of prompt quality and reflection quality, both rated by the teacher. See how it is calculated below."
						value={latest?.collaboration_index ?? null}
						delta={trendOf('collaboration_index')?.delta ?? null}
						direction={trendOf('collaboration_index')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => `${Math.round(value)}`}
					/>
					<EduTrendStat
						label="AI Share"
						hint="Characters that came from AI insert or in-app AI paste, over the whole draft."
						value={latest?.ai_ratio ?? null}
						delta={trendOf('ai_ratio')?.delta ?? null}
						direction={trendOf('ai_ratio')?.direction ?? null}
						format={(value) => formatRatioPercent(value)}
					/>
					<EduTrendStat
						label="Reflection Quality"
						hint="The teacher's 1—5 rating of the reflection, mapped onto 0—100."
						value={latest?.reflection_quality ?? null}
						delta={trendOf('reflection_quality')?.delta ?? null}
						direction={trendOf('reflection_quality')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => `${Math.round(value)}`}
					/>
					<EduTrendStat
						label="Prompt Quality"
						hint="The teacher's 1—5 rating of how the AI was questioned, mapped onto 0—100. Empty when there was no AI conversation."
						value={latest?.prompt_quality ?? null}
						delta={trendOf('prompt_quality')?.delta ?? null}
						direction={trendOf('prompt_quality')?.direction ?? null}
						higherIsBetter="yes"
						format={(value) => `${Math.round(value)}`}
					/>
				</div>

				<div class="grid gap-8 lg:grid-cols-2">
					<div>
						<div class="mb-2 text-xs font-medium text-gray-500 dark:text-gray-400">
							{$i18n.t('AI Share')}
						</div>
						<EduTrendChart
							{labels}
							{axisLabels}
							min={0}
							max={100}
							series={[seriesOf('ai_ratio', 'AI Share', 'rose', (value) => value * 100)]}
							formatValue={(value) => `${Math.round(value)}%`}
						/>
					</div>
					<div>
						<div class="mb-2 text-xs font-medium text-gray-500 dark:text-gray-400">
							{$i18n.t('Prompt and Reflection Quality')}
						</div>
						<EduTrendChart
							{labels}
							{axisLabels}
							min={0}
							max={100}
							series={[
								seriesOf('prompt_quality', 'Prompt Quality', 'sky'),
								seriesOf('reflection_quality', 'Reflection Quality', 'amber')
							]}
							formatValue={(value) => `${Math.round(value)}`}
						/>
					</div>
				</div>
			</EduCard>
		{/if}

		<!-- 轮次进步：退回—重交之间的改动幅度 -->
		{#if activeSection === 'rounds'}
			<EduCard variant={cardVariant}>
				<div class="mb-1 flex flex-wrap items-center gap-2 text-sm font-semibold">
					{$i18n.t('Revision Between Rounds')}
					<EduBadge>{$i18n.t('Same-assignment round improvement')}</EduBadge>
				</div>
				<div class="mb-4 text-xs text-gray-500 dark:text-gray-400">
					{$i18n.t('How much changed after the teacher returned the work.')}
				</div>
				{#if !profile.round_progress?.length}
					<EduEmpty>{$i18n.t('No resubmissions yet.')}</EduEmpty>
				{:else}
					<div class="space-y-3">
						{#each profile.round_progress as item}
							<EduTile>
								<div class="flex flex-wrap items-center justify-between gap-3">
									<div>
										<div class="font-medium text-gray-900 dark:text-gray-100">
											{item.assignment_title}
										</div>
										<div class="mt-1 text-xs text-gray-500 dark:text-gray-400">
											{$i18n.t('Round {{round}}', { round: item.from_round })} →
											{$i18n.t('Round {{round}}', { round: item.to_round })}
										</div>
									</div>
									<div class="flex flex-wrap items-center gap-2 text-xs">
										<EduBadge tone={item.revision_ratio >= 20 ? 'emerald' : 'amber'}>
											{$i18n.t('Rewritten')}: {item.revision_ratio}%
										</EduBadge>
										<EduBadge>
											{item.char_delta >= 0 ? '+' : ''}{item.char_delta}
											{$i18n.t('chars')}
										</EduBadge>
										{#if item.score_delta != null}
											<EduBadge tone={item.score_delta > 0 ? 'emerald' : 'gray'}>
												{$i18n.t('Score')}: {item.score_delta > 0 ? '+' : ''}{item.score_delta}
											</EduBadge>
										{/if}
										{#if item.turnaround_seconds != null}
											<span class="text-gray-500 dark:text-gray-400">
												{$i18n.t('Turnaround')}: {formatDuration(item.turnaround_seconds, t)}
											</span>
										{/if}
									</div>
								</div>
							</EduTile>
						{/each}
					</div>
				{/if}
			</EduCard>
		{/if}

		<!-- 作业清单：未提交的也要在，缺交本身是画像的一部分 -->
		{#if activeSection === 'assignments'}
			<EduCard variant={cardVariant}>
				<div class="mb-4 text-sm font-semibold">{$i18n.t('Assignment History')}</div>
				{#if !profile.assignments?.length}
					<EduEmpty>{$i18n.t('No assignments yet.')}</EduEmpty>
				{:else}
					<div class="space-y-3">
						{#each profile.assignments as item}
							<div
								class={variant === 'teacher'
									? `${RW_SUBCARD} px-4 py-3.5 text-sm`
									: 'rounded-2xl border border-gray-200 px-4 py-4 text-sm dark:border-gray-800'}
							>
								<div class="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
									<div>
										<div class="font-medium text-gray-900 dark:text-gray-100">
											{item.assignment.title}
										</div>
										<div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
											<EduBadge tone={STATUS_TONES[item.review_status] ?? 'gray'}>
												{item.review_status === 'unsubmitted'
													? $i18n.t('Unsubmitted')
													: getReviewStatusLabel(item.review_status, t)}
											</EduBadge>
											{#if item.score != null}
												<EduBadge tone="emerald">
													{$i18n.t('Score')}: {item.score}/{item.assignment.score_max}
												</EduBadge>
											{/if}
											{#if item.round_no != null && item.round_no > 1}
												<EduBadge>{$i18n.t('Round {{round}}', { round: item.round_no })}</EduBadge>
											{/if}
											{#if item.submitted_at}
												<span class="text-gray-500 dark:text-gray-400">
													{formatEpoch(item.submitted_at)}
												</span>
											{/if}
										</div>
									</div>
									{#if variant === 'teacher' && item.submission_id}
										{#if canOpenAssignment(item.assignment.id)}
											<EduButton
												variant="primary"
												class="shrink-0 self-start"
												on:click={() => dispatch('open', { submissionId: item.submission_id })}
											>
												{$i18n.t('Open')}
											</EduButton>
										{:else}
											<span class="shrink-0 self-start text-xs text-gray-500 dark:text-gray-400">
												{$i18n.t('Submitted in another classroom')}
											</span>
										{/if}
									{/if}
								</div>
							</div>
						{/each}
					</div>
				{/if}
			</EduCard>
		{/if}

		<!-- 指数对教师不做黑箱：构成随教师端接口返回，这里如实列出。
		     学生端不给 —— 阈值一公开就是刷分说明书（改够三成、写满三天），
		     学生看到的是自己的指标值和趋势。 -->
		{#if activeSection === 'overview' && variant === 'teacher' && 'index_formula' in profile}
			<EduCard variant="paper" tone="muted">
				<details>
					<summary class="cursor-pointer text-sm font-semibold">
						{$i18n.t('How these indexes are calculated')}
					</summary>
					<div class="mt-4 space-y-3 text-xs text-gray-600 dark:text-gray-400">
						<p>
							{$i18n.t(
								'Process Index = average of revision depth (deleted-or-replaced chars / written chars, {{ratio}}% counts as full), writing span (span / {{days}} days), and pacing (1 − end-loaded share). Each part is capped at 100. Missing revision or timing evidence leaves the index unavailable.',
								{
									ratio: Math.round(
										(profile.index_formula?.process_index?.revision_depth?.target ?? 0.3) * 100
									),
									days: Math.round(
										(profile.index_formula?.process_index?.span_effort?.target ?? 259200) / 86400
									)
								}
							)}
						</p>
						<p>
							{$i18n.t(
								'Collaboration Index averages the applicable teacher-rated qualities. With no student questions, only reflection applies; with no reflection answers, only question quality applies. With neither, the index is not applicable. Counts are for reference only.'
							)}
						</p>
						<p>
							{$i18n.t(
								'Reflection and prompt quality are the 1—5 ratings you give when you review, mapped onto 0—100. They stay empty until the submission is reviewed.'
							)}
						</p>
						<p class="text-gray-500 dark:text-gray-500">
							{$i18n.t(
								'Risk signals such as large bursts and suspected unmarked imports are shown on each submission page and never feed into these indexes.'
							)}
						</p>
					</div>
				</details>
			</EduCard>
		{/if}
	</div>
{/if}

<ConfirmDialog bind:this={confirmation} />
