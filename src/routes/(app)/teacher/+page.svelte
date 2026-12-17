<script lang="ts">
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onDestroy, onMount } from 'svelte';
	import { get } from 'svelte/store';
	import { goto } from '$app/navigation';
	import { toast } from 'svelte-sonner';
	import dayjs from '$lib/dayjs';
	import relativeTime from 'dayjs/plugin/relativeTime';

	import {
		getTeacherOverview,
		getEducationNotificationSummary,
		markEducationNotificationsRead
	} from '$lib/apis/education';
	import { config, educationNotificationSummary } from '$lib/stores';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import TeacherStatStrip, {
		type TeacherStatItem
	} from '$lib/components/education/TeacherStatStrip.svelte';
	import EduBadge from '$lib/components/education/EduBadge.svelte';
	import Plus from '$lib/components/icons/Plus.svelte';
	import EduEmpty from '$lib/components/education/EduEmpty.svelte';
	import EduRiskBadges from '$lib/components/education/EduRiskBadges.svelte';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_LINK,
		RW_PANEL_HEADER,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_STATE_ERROR,
		RW_STATE_MUTED
	} from '$lib/components/education/authoring-styles';
	import {
		formatEpoch,
		getClassroomDisplayName,
		getReviewStatusLabel,
		resolveErrorMessage
	} from '$lib/utils/education';

	// 总览回答「今天要做什么」,不是「我有什么」:每个数都能点进对应的待办列表,
	// 下面是需要跟进的作业(快截止的、截止了还有人没交或没批的)和最新提交。

	dayjs.extend(relativeTime);

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	// 相对时间跟随界面语言：dayjs 默认只有英文，中文界面里会渲染成 "2 hours ago"。
	$: formatRelative = (timestamp: number) =>
		dayjs(timestamp * 1000)
			.locale($i18n.language)
			.fromNow();

	const REVIEW_STATUS_TONES = { pending: 'amber', reviewed: 'emerald', returned: 'sky' };

	let overview = null;
	let loading = true;
	let loadError = '';
	let destroyed = false;
	let unsubscribeNotifications;
	let notificationsInitialized = false;

	const isPastDue = (item) => item.assignment.due_at * 1000 < Date.now();

	$: statItems = overview
		? ([
				{
					label: 'To Review',
					value: overview.pending_review_count,
					tone: overview.pending_review_count > 0 ? ('amber' as const) : ('default' as const),
					hint: 'Submissions awaiting feedback',
					href: '/teacher/review?status=pending'
				},
				...($config?.features?.enable_education_return
					? [
							{
								label: 'Returned',
								value: overview.returned_count,
								tone: 'default' as const,
								hint: 'Waiting for the student to resubmit',
								href: '/teacher/review?status=returned'
							}
						]
					: []),
				{
					label: 'Due Within 48 Hours',
					value: overview.due_soon_count,
					hint: 'Ongoing assignments closing soon'
				},
				{
					label: 'Missing After Deadline',
					value: overview.overdue_unsubmitted_count,
					tone: overview.overdue_unsubmitted_count > 0 ? ('rose' as const) : ('default' as const),
					hint: 'Students who have not submitted past-due work'
				}
			] satisfies TeacherStatItem[])
		: [];

	const loadOverview = async () => {
		try {
			overview = await getTeacherOverview(localStorage.token);
			loadError = '';
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
	};

	onMount(async () => {
		await loadOverview();
		if (destroyed) return;
		// 与学生端首页同一模式:收到教学通知(store 刷新)时后台重拉;跳过订阅触发的初始值
		unsubscribeNotifications = educationNotificationSummary.subscribe(() => {
			if (!notificationsInitialized) {
				notificationsInitialized = true;
				return;
			}
			loadOverview();
		});
	});

	onDestroy(() => {
		destroyed = true;
		unsubscribeNotifications?.();
	});
	async function openModelSettings(id: string) {
		await goto(`/teacher/assignments/${id}/settings`);
		try {
			await markEducationNotificationsRead(localStorage.token, {
				types: ['teaching_model_unavailable'],
				assignment_id: id
			});
			educationNotificationSummary.set(await getEducationNotificationSummary(localStorage.token));
		} catch (error) {
			console.error('Could not mark teaching notification as read', error);
		}
	}
</script>

<TeacherPageShell title={$i18n.t('Teaching Overview')}>
	<!-- 布置作业是总览页最常用的一步;还没有班级时由正文的空态引导先建班 -->
	<svelte:fragment slot="nav-actions">
		{#if overview?.classroom_count > 0}
			<button
				type="button"
				class={RW_BTN_PRIMARY}
				on:click={() => goto('/teacher/assignments/new')}
			>
				<Plus className="size-4" strokeWidth="2.5" />
				{$i18n.t('New Assignment')}
			</button>
		{/if}
	</svelte:fragment>

	<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
		{#each Object.entries($educationNotificationSummary?.by_assignment ?? {}) as [id, counts]}
			{#if counts.teaching_model_unavailable}
				<button
					type="button"
					class="flex w-full items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50/90 px-4 py-2.5 text-left text-xs font-medium text-amber-800 transition hover:bg-amber-100/70 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-200"
					on:click={() => openModelSettings(id)}
				>
					<span>{$i18n.t('有作业的初读模型不可用，查看作业设置')}</span>
					<span aria-hidden="true">&rarr;</span>
				</button>
			{/if}
		{/each}
		{#if loadError}
			<div class={RW_STATE_ERROR}>{loadError}</div>
		{:else if loading}
			<div class={RW_STATE_MUTED}>{$i18n.t('Loading teaching overview...')}</div>
		{:else if overview.classroom_count === 0}
			<div class="{RW_PAPER_SHEET} px-6 py-10 text-center">
				<div class="text-base font-semibold text-[#15314E] dark:text-gray-100">
					{$i18n.t('Start by creating a classroom')}
				</div>
				<div class="mx-auto mt-1.5 max-w-md text-sm text-[#647084] dark:text-gray-400">
					{$i18n.t('Students join with its invite code; then you can publish assignments to it.')}
				</div>
				<button
					type="button"
					class="{RW_BTN_PRIMARY} mt-5"
					on:click={() => goto('/teacher/classrooms')}
				>
					{$i18n.t('Create Classroom')}
				</button>
			</div>
		{:else}
			<TeacherStatStrip items={statItems} />

			<div class="grid gap-5 lg:grid-cols-[1.28fr_0.92fr] lg:items-start">
				<section class="{RW_PAPER_SHEET} overflow-hidden">
					<div class={RW_PANEL_HEADER}>
						<div class="flex items-center gap-2">
							<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
								{$i18n.t('Assignments to Follow Up')}
							</h2>
							{#if overview.followup_assignments.length > 0}
								<span class={RW_SECTION_BADGE}>{overview.followup_assignments.length}</span>
							{/if}
						</div>
						<button type="button" class={RW_LINK} on:click={() => goto('/teacher/assignments')}>
							{$i18n.t('View all')}
						</button>
					</div>
					{#if overview.followup_assignments.length === 0}
						<div class="px-4 py-8 text-center text-sm text-[#647084] dark:text-gray-400">
							{$i18n.t('Nothing to follow up on right now.')}
						</div>
					{:else}
						<div class="divide-y divide-[#EEF1F5] dark:divide-gray-800">
							{#each overview.followup_assignments as item (item.assignment.id)}
								{@const unsubmitted = Math.max(item.student_count - item.submission_count, 0)}
								{@const ratio =
									item.student_count > 0
										? Math.min(100, Math.round((item.submission_count / item.student_count) * 100))
										: 0}
								<div
									class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2.5 px-4 py-3 text-sm transition hover:bg-[#FAF8F4]/70 dark:hover:bg-gray-800/40"
								>
									<a
										href={`/teacher/assignments/${item.assignment.id}`}
										class="min-w-40 flex-1 hover:underline"
									>
										<div class="truncate font-medium text-[#253448] dark:text-gray-100">
											{item.assignment.title}
										</div>
										<div class="mt-0.5 truncate text-xs text-[#647084] dark:text-gray-400">
											{item.classroom ? getClassroomDisplayName(item.classroom.name, t) : ''}
										</div>
									</a>
									<div class="flex flex-wrap items-center gap-2.5">
										<EduBadge
											soft
											tone={isPastDue(item)
												? 'rose'
												: item.assignment.due_at * 1000 - Date.now() < 48 * 3600 * 1000
													? 'amber'
													: 'gray'}
											title={formatEpoch(item.assignment.due_at)}
										>
											{isPastDue(item) ? $i18n.t('Past Due') : $i18n.t('Due')}
											{formatRelative(item.assignment.due_at)}
										</EduBadge>
										<div
											class="flex items-center gap-1.5"
											title={`${item.submission_count}/${item.student_count}`}
										>
											<div
												class="h-1.5 w-12 overflow-hidden rounded-full bg-[#EEF1F5] dark:bg-gray-800"
											>
												<div
													class="h-full rounded-full bg-[#20406A] dark:bg-sky-400"
													style={`width: ${ratio}%`}
												></div>
											</div>
											<span
												class="w-11 text-right text-xs font-medium tabular-nums text-[#4A596D] dark:text-gray-300"
											>
												{item.submission_count}/{item.student_count}
											</span>
										</div>
										<div class="flex items-center gap-1.5">
											{#if item.pending_review_count > 0}
												<button
													type="button"
													class="inline-flex items-center justify-center rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 transition hover:bg-amber-100 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
													on:click={() =>
														goto(
															`/teacher/assignments/${item.assignment.id}/submissions?status=pending`
														)}
												>
													{$i18n.t('Review {{count}}', { count: item.pending_review_count })}
												</button>
											{/if}
											{#if unsubmitted > 0}
												<button
													type="button"
													class="{RW_BTN_SECONDARY} !px-2.5 !py-1"
													on:click={() =>
														goto(
															`/teacher/assignments/${item.assignment.id}/submissions?status=unsubmitted`
														)}
												>
													{$i18n.t('{{count}} missing', { count: unsubmitted })}
												</button>
											{/if}
										</div>
									</div>
								</div>
							{/each}
						</div>
					{/if}
				</section>

				<section class="{RW_PAPER_SHEET} overflow-hidden">
					<div class={RW_PANEL_HEADER}>
						<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
							{$i18n.t('Recent Submissions')}
						</h2>
						<button
							type="button"
							class={RW_LINK}
							on:click={() => goto('/teacher/review?status=all')}
						>
							{$i18n.t('View all')}
						</button>
					</div>
					{#if overview.recent_submissions.length === 0}
						<div class="px-4 py-8"><EduEmpty>{$i18n.t('No submissions yet.')}</EduEmpty></div>
					{:else}
						<div class="divide-y divide-[#EEF1F5] dark:divide-gray-800">
							{#each overview.recent_submissions as item (item.submission.id)}
								<a
									href={`/teacher/submissions/${item.submission.id}`}
									class="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-4 py-3 text-sm transition hover:bg-[#FAF8F4]/80 dark:hover:bg-gray-800/50"
								>
									<div class="min-w-0 flex-1">
										<div class="truncate font-medium text-[#253448] dark:text-gray-100">
											{item.student_name}
										</div>
										<div class="mt-0.5 truncate text-xs text-[#647084] dark:text-gray-400">
											{item.assignment.title}
										</div>
									</div>
									<div class="flex shrink-0 flex-wrap items-center gap-2">
										<EduRiskBadges summary={item.risk_summary} />
										<EduBadge soft tone={REVIEW_STATUS_TONES[item.review_status] ?? 'gray'}>
											{getReviewStatusLabel(item.review_status, t)}
										</EduBadge>
										<span
											class="w-18 text-right text-xs tabular-nums text-[#647084] dark:text-gray-400"
											title={formatEpoch(item.submission.submitted_at)}
										>
											{formatRelative(item.submission.submitted_at)}
										</span>
									</div>
								</a>
							{/each}
						</div>
					{/if}
				</section>
			</div>
		{/if}
	</div>
</TeacherPageShell>
