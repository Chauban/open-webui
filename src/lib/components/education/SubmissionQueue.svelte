<script lang="ts">
	import SubmissionTimingBadge from './SubmissionTimingBadge.svelte';
	import { navigateTableRow } from '$lib/utils/education-navigation';
	import { isRevision } from '$lib/utils/task-types';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';
	import dayjs from '$lib/dayjs';
	import relativeTime from 'dayjs/plugin/relativeTime';

	import {
		getEducationNotificationSummary,
		getTeacherAssignments,
		getTeacherClassrooms,
		getTeacherReview,
		markEducationNotificationsRead
	} from '$lib/apis/education';
	import { config, educationNotificationSummary } from '$lib/stores';
	import EduBadge from './EduBadge.svelte';
	import EduRiskBadges from './EduRiskBadges.svelte';
	import RevisionOverviewCell from './RevisionOverviewCell.svelte';
	import {
		RW_BTN_SECONDARY,
		RW_FILTER_FIELD,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_TABLE_HEAD,
		RW_TABLE_ROW,
		rwFilterToggle,
		rwSegmentTab
	} from './authoring-styles';
	import {
		formatEpoch,
		getClassroomDisplayName,
		getReviewStatusLabel,
		resolveErrorMessage
	} from '$lib/utils/education';

	// 批改队列与「某份作业的提交」是同一份列表:此前一个是卡片、一个是表格,
	// 状态标签的顺序和默认值不同,作业页还缺「已退回」,两边露出的信号也不一样
	// (一边只有过程风险,一边只有学生自述)。现在合成一个组件,作业页只是固定了 assignmentId。

	/** 固定到某份作业:隐藏作业/班级列与对应筛选。 */
	export let assignmentId = '';
	export let status: 'pending' | 'returned' | 'reviewed' | 'all' | 'unsubmitted' = 'pending';
	/** 传数字才显示「未提交」标签;其内容由调用方用 unsubmitted 插槽提供。 */
	export let unsubmittedCount: number | null = null;
	export let initialClassroomId = '';
	export let initialAssignmentId = '';

	dayjs.extend(relativeTime);

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	$: formatRelative = (timestamp: number) =>
		dayjs(timestamp * 1000)
			.locale($i18n.language)
			.fromNow();

	const PAGE_SIZE = 50;
	const STATUS_TABS = [
		{ value: 'pending', label: 'To Review' },
		{ value: 'returned', label: 'Returned' },
		{ value: 'reviewed', label: 'Reviewed' },
		{ value: 'all', label: 'All' }
	] as const;
	const STATUS_TONES = { pending: 'amber', reviewed: 'emerald', returned: 'sky' };

	let items = [];
	let total = 0;
	let loading = true;
	let loadingMore = false;
	let loadError = '';
	let selectedClassroom = initialClassroomId || 'all';
	let selectedAssignment = initialAssignmentId || 'all';
	let onlySuspected = false;
	let onlyBursts = false;
	let sortBy = 'latest';
	let classrooms = [];
	let assignments = [];
	let loadSeq = 0;
	let mounted = false;

	$: scoped = Boolean(assignmentId);
	// 修订初稿作业「用了 AI 吗」永远是用了(首轮通读是平台发起的)，这一列改看修改清单。
	$: reviseCount = items.filter((item) => isRevision(item.assignment.task_mode)).length;
	$: lastColumnLabel =
		reviseCount === 0
			? $i18n.t('AI Use')
			: reviseCount === items.length
				? $i18n.t('修订记录')
				: $i18n.t('AI 使用 / 修订记录');
	// 作业下拉跟着班级走,选了班级就只列那个班的作业。
	$: assignmentOptions = assignments.filter(
		(item) => selectedClassroom === 'all' || item.classroom?.id === selectedClassroom
	);

	const buildQueryParams = (offset: number) => ({
		review_status: status === 'all' || status === 'unsubmitted' ? undefined : status,
		classroom_id: scoped || selectedClassroom === 'all' ? undefined : selectedClassroom,
		assignment_id: scoped
			? assignmentId
			: selectedAssignment === 'all'
				? undefined
				: selectedAssignment,
		sort: sortBy,
		only_suspected: onlySuspected ? true : undefined,
		only_bursts: onlyBursts ? true : undefined,
		limit: PAGE_SIZE,
		offset
	});

	export const reload = async () => {
		if (status === 'unsubmitted') return;
		const seq = ++loadSeq;
		loading = true;
		try {
			const res = await getTeacherReview(localStorage.token, buildQueryParams(0));
			if (seq !== loadSeq) return;
			items = res.items ?? [];
			total = res.total ?? items.length;
			loadError = '';
		} catch (error) {
			if (seq !== loadSeq) return;
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			if (seq === loadSeq) loading = false;
		}
	};

	const loadMore = async () => {
		const seq = loadSeq;
		loadingMore = true;
		try {
			const res = await getTeacherReview(localStorage.token, buildQueryParams(items.length));
			if (seq !== loadSeq) return;
			items = [...items, ...(res.items ?? [])];
			total = res.total ?? total;
		} catch (error) {
			if (seq !== loadSeq) return;
			toast.error(resolveErrorMessage(error, t));
		} finally {
			if (seq === loadSeq) loadingMore = false;
		}
	};

	const selectStatus = (value: typeof status) => {
		if (status === value) return;
		status = value;
		reload();
	};

	const selectClassroom = () => {
		if (
			selectedAssignment !== 'all' &&
			!assignmentOptions.some((item) => item.assignment.id === selectedAssignment)
		) {
			selectedAssignment = 'all';
		}
		reload();
	};

	const clearSubmissionNotifications = async () => {
		try {
			await markEducationNotificationsRead(localStorage.token, {
				...(scoped ? { assignment_id: assignmentId } : {}),
				types: ['submission_created']
			});
			if (!mounted) return;
			const summary = await getEducationNotificationSummary(localStorage.token).catch(() => null);
			if (mounted) educationNotificationSummary.set(summary);
		} catch (error) {
			console.error('Failed to mark education notifications as read:', error);
		}
	};

	onMount(() => {
		mounted = true;
		let refreshing = false;
		let pending = false;
		const refresh = async () => {
			pending = true;
			if (refreshing) return;
			refreshing = true;
			try {
				while (mounted && pending) {
					pending = false;
					await reload();
					if (mounted) await clearSubmissionNotifications();
				}
			} finally {
				refreshing = false;
			}
		};
		const onSubmission = (event: Event) => {
			if (!assignmentId || (event as CustomEvent<string>).detail === assignmentId) void refresh();
		};
		window.addEventListener('education:submission-created', onSubmission);
		void refresh();
		if (!scoped) {
			getTeacherClassrooms(localStorage.token)
				.then((res) => (classrooms = res ?? []))
				.catch(() => {});
			getTeacherAssignments(localStorage.token)
				.then((res) => (assignments = res ?? []))
				.catch(() => {});
		}
		return () => {
			mounted = false;
			loadSeq++;
			window.removeEventListener('education:submission-created', onSubmission);
		};
	});
</script>

<div class="{RW_PAPER_SHEET} mb-4 flex flex-wrap items-center justify-between gap-2.5 p-2.5">
	<div
		class="inline-flex flex-wrap gap-0.5 rounded-lg border border-[#DCE2E9] bg-[#F7F3EA]/75 p-0.5 dark:border-gray-700 dark:bg-gray-850"
	>
		{#each STATUS_TABS.filter((tab) => tab.value !== 'returned' || $config?.features?.enable_education_return) as tab}
			<button
				type="button"
				class={rwSegmentTab(status === tab.value)}
				on:click={() => selectStatus(tab.value)}
			>
				{$i18n.t(tab.label)}
			</button>
		{/each}
		{#if unsubmittedCount !== null}
			<button
				type="button"
				class={rwSegmentTab(status === 'unsubmitted')}
				on:click={() => selectStatus('unsubmitted')}
			>
				{$i18n.t('Unsubmitted')} ({unsubmittedCount})
			</button>
		{/if}
	</div>

	{#if status !== 'unsubmitted'}
		<div class="flex flex-wrap items-center gap-2 text-sm">
			{#if !scoped}
				<select
					class={RW_FILTER_FIELD}
					aria-label={$i18n.t('Classroom')}
					bind:value={selectedClassroom}
					on:change={selectClassroom}
				>
					<option value="all">{$i18n.t('All Classrooms')}</option>
					{#each classrooms as item}
						<option value={item.classroom.id}
							>{getClassroomDisplayName(item.classroom.name, t)}</option
						>
					{/each}
				</select>
				<select
					class="max-w-56 {RW_FILTER_FIELD}"
					aria-label={$i18n.t('Assignment')}
					bind:value={selectedAssignment}
					on:change={() => reload()}
				>
					<option value="all">{$i18n.t('All Assignments')}</option>
					{#each assignmentOptions as item}
						<option value={item.assignment.id}>{item.assignment.title}</option>
					{/each}
				</select>
			{/if}
			<select
				class={RW_FILTER_FIELD}
				aria-label={$i18n.t('Sort')}
				bind:value={sortBy}
				on:change={() => reload()}
			>
				<option value="latest">{$i18n.t('Sort by Latest')}</option>
				<option value="suspected">{$i18n.t('Sort by Suspected Imports')}</option>
				<option value="burst">{$i18n.t('Sort by Large Bursts')}</option>
			</select>
			<button
				type="button"
				class={rwFilterToggle(onlySuspected, 'rose')}
				aria-pressed={onlySuspected}
				on:click={() => {
					onlySuspected = !onlySuspected;
					reload();
				}}
			>
				{$i18n.t('Only Suspected Imports')}
			</button>
			<button
				type="button"
				class={rwFilterToggle(onlyBursts, 'amber')}
				aria-pressed={onlyBursts}
				on:click={() => {
					onlyBursts = !onlyBursts;
					reload();
				}}
			>
				{$i18n.t('Only Large Bursts')}
			</button>
			{#if !loading && !loadError && items.length > 0}
				<span class="ml-1 inline-flex items-center gap-1 text-xs text-[#647084] dark:text-gray-400">
					<span class={RW_SECTION_BADGE}>{total}</span>
					<span class="hidden sm:inline">{$i18n.t('{{count}} submissions', { count: total })}</span>
				</span>
			{/if}
		</div>
	{/if}
</div>

{#if status === 'unsubmitted'}
	<slot name="unsubmitted" />
{:else if loadError}
	<div class={RW_STATE_ERROR}>{loadError}</div>
{:else if loading}
	<div class={RW_STATE_MUTED}>{$i18n.t('Loading review queue...')}</div>
{:else if items.length === 0}
	<div class={RW_STATE_MUTED}>
		{status === 'pending'
			? $i18n.t('Nothing waiting for review.')
			: $i18n.t('No submissions match the current filters.')}
	</div>
{:else}
	<div class="{RW_PAPER_SHEET} overflow-hidden">
		<div class="overflow-x-auto">
			<table class="w-full min-w-[44rem] text-sm">
				<thead class={RW_TABLE_HEAD}>
					<tr>
						<th class="px-4 py-2.5 font-medium">{$i18n.t('Student')}</th>
						<th class="px-4 py-2.5 font-medium">{$i18n.t('Submitted At')}</th>
						<th class="px-4 py-2.5 font-medium">{$i18n.t('Status')}</th>
						<th class="px-4 py-2.5 font-medium">{$i18n.t('Process Signals')}</th>
						<th class="px-4 py-2.5 font-medium">{lastColumnLabel}</th>
						<th class="w-8"></th>
					</tr>
				</thead>
				<tbody>
					{#each items as item (item.submission.id)}
						<tr
							class="cursor-pointer {RW_TABLE_ROW}"
							on:click={(event) =>
								navigateTableRow(event, `/teacher/submissions/${item.submission.id}`)}
						>
							<td class="px-4 py-3">
								<a
									href={`/teacher/submissions/${item.submission.id}`}
									class="font-medium text-[#253448] hover:text-[#20406A] hover:underline dark:text-gray-100 dark:hover:text-sky-300"
								>
									{item.student_name}
								</a>
								{#if item.submission.round_no > 1}
									<EduBadge soft tone="sky" class="ml-1.5">
										{$i18n.t('Round {{round}}', { round: item.submission.round_no })}
									</EduBadge>
								{/if}
								{#if !scoped}
									<div class="mt-0.5 truncate text-xs text-[#647084] dark:text-gray-400">
										{item.assignment.title}
										{#if item.classroom}
											· {getClassroomDisplayName(item.classroom.name, t)}
										{/if}
									</div>
								{/if}
							</td>
							<td
								class="whitespace-nowrap px-4 py-3 text-[#4A596D] dark:text-gray-300"
								title={formatEpoch(item.submission.submitted_at)}
							>
								{formatRelative(item.submission.submitted_at)}
								<SubmissionTimingBadge timing={item.timing} />
							</td>
							<td class="whitespace-nowrap px-4 py-3">
								<EduBadge soft tone={STATUS_TONES[item.review_status] ?? 'gray'}>
									{getReviewStatusLabel(item.review_status, t)}
								</EduBadge>
								{#if item.review_status === 'reviewed' && item.score !== null && item.score !== undefined}
									<span class="ml-1.5 font-medium tabular-nums text-[#253448] dark:text-gray-200">
										{item.score}/{item.assignment.score_max}
									</span>
								{/if}
							</td>
							<td class="px-4 py-3">
								<EduRiskBadges summary={item.risk_summary} />
								{#if item.first_read_bypass}
									<EduBadge soft tone="amber" class="ml-1">
										{$i18n.t('平台故障无初读提交（非学生责任）')}
									</EduBadge>
								{/if}
								{#if !(item.risk_summary?.suspected_unmarked_import_count || item.risk_summary?.burst_count || item.risk_summary?.ai_pasted_chars || item.first_read_bypass)}
									<span class="text-gray-300 dark:text-gray-600">—</span>
								{/if}
							</td>
							<td class="px-4 py-3 text-[#4A596D] dark:text-gray-300">
								{#if isRevision(item.assignment.task_mode)}
									<RevisionOverviewCell overview={item.revision_overview} />
								{:else}
									<span class="whitespace-nowrap">
										{item.reflection
											? item.reflection.ai_used
												? $i18n.t('Used AI')
												: $i18n.t('Did not use AI')
											: '—'}
									</span>
								{/if}
							</td>
							<td class="pr-4 text-gray-300 dark:text-gray-600" aria-hidden="true">&rsaquo;</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</div>

	{#if items.length < total}
		<div class="mt-5 flex justify-center">
			<button type="button" class={RW_BTN_SECONDARY} disabled={loadingMore} on:click={loadMore}>
				{loadingMore ? $i18n.t('Loading...') : $i18n.t('Load More')}
				({items.length}/{total})
			</button>
		</div>
	{/if}
{/if}
