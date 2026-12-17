<script lang="ts">
	import { isRevision, taskTypeLabel } from '$lib/utils/task-types';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { get } from 'svelte/store';
	import { config } from '$lib/stores';
	import { toast } from 'svelte-sonner';
	import dayjs from '$lib/dayjs';
	import relativeTime from 'dayjs/plugin/relativeTime';

	import { getTeacherAssignment } from '$lib/apis/education';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import TeacherStatStrip, {
		type TeacherStatItem
	} from '$lib/components/education/TeacherStatStrip.svelte';
	import EduActionMenu from '$lib/components/education/EduActionMenu.svelte';
	import EduBadge from '$lib/components/education/EduBadge.svelte';
	import {
		RW_BTN_SECONDARY,
		RW_LINK,
		RW_PANEL_HEADER,
		RW_PAPER_SHEET,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_SUBCARD,
		RW_WARM_STRIP
	} from '$lib/components/education/authoring-styles';
	import { assignmentTabs } from '$lib/components/education/teacher-nav';
	import { formatEpoch, getClassroomDisplayName, resolveErrorMessage } from '$lib/utils/education';

	// 作业首页此前是一整张编辑表单,老师点「打开作业」多半是想看进度。
	// 现在首页只答「交得怎么样、还要做什么」,编辑挪到「设置」标签。

	dayjs.extend(relativeTime);

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	const COACHING_TITLES = { socratic: 'Socratic', balanced: 'Balanced', hands_off: 'Hands-off' };
	const assignmentId = $page.params.assignmentId;

	let item = null;
	let loading = true;
	let loadError = '';

	$: assignment = item?.assignment;
	$: isPastDue = (assignment?.due_at ?? 0) * 1000 < Date.now();
	$: unsubmittedCount = Math.max((item?.student_count ?? 0) - (item?.submission_count ?? 0), 0);
	$: base = `/teacher/assignments/${assignmentId}`;
	$: progressSegments = item
		? [
				{ key: 'reviewed', count: item.reviewed_count, className: 'bg-emerald-500' },
				{ key: 'returned', count: item.returned_count, className: 'bg-sky-400' },
				{ key: 'pending', count: item.pending_review_count, className: 'bg-amber-400' },
				{ key: 'unsubmitted', count: unsubmittedCount, className: 'bg-[#E5EAF0] dark:bg-gray-700' }
			]
		: [];
	$: statItems = item
		? ([
				{
					label: 'Submitted',
					value: `${item.submission_count}/${item.student_count}`,
					hint: 'Students who handed in the current round',
					href: `${base}/submissions?status=all`
				},
				{
					label: 'To Review',
					value: item.pending_review_count,
					tone: item.pending_review_count > 0 ? ('amber' as const) : ('default' as const),
					href: `${base}/submissions?status=pending`
				},
				...($config?.features?.enable_education_return
					? [
							{
								label: 'Returned',
								value: item.returned_count,
								hint: 'Waiting for the student to resubmit',
								href: `${base}/submissions?status=returned`
							}
						]
					: []),
				{
					label: 'Unsubmitted',
					value: unsubmittedCount,
					hint: 'Remind them or grant an extension',
					href: `${base}/submissions?status=unsubmitted`
				}
			] satisfies TeacherStatItem[])
		: [];

	const copyWriteLink = async () => {
		const link = `${window.location.origin}/assignments/${assignmentId}/write`;
		try {
			await navigator.clipboard.writeText(link);
			toast.success(t('Write link copied.'));
		} catch {
			toast.error(t('Failed to copy write link.'));
		}
	};

	onMount(async () => {
		try {
			item = await getTeacherAssignment(localStorage.token, assignmentId);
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
	title={assignment?.title ?? ''}
	tabs={assignmentTabs(assignmentId)}
>
	<svelte:fragment slot="nav-actions">
		{#if item}
			<button type="button" class={RW_BTN_SECONDARY} on:click={copyWriteLink}>
				{$i18n.t('Copy Student Link')}
			</button>
			<EduActionMenu
				items={[
					{
						label: 'Duplicate as New Assignment',
						onClick: () => goto(`/teacher/assignments/new?from=${assignmentId}`)
					}
				]}
			/>
		{/if}
	</svelte:fragment>

	<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
		{#if loading}
			<div class={RW_STATE_MUTED}>{$i18n.t('Loading assignment...')}</div>
		{:else if loadError}
			<div class={RW_STATE_ERROR}>{loadError}</div>
		{:else}
			<div
				class="{RW_WARM_STRIP} flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3.5 py-2 text-xs text-[#4A596D] dark:text-gray-300"
			>
				{#if item.classroom}
					<a
						href={`/teacher/classrooms/${item.classroom.id}`}
						class="font-medium text-[#20406A] hover:underline dark:text-sky-300"
					>
						{getClassroomDisplayName(item.classroom.name, t)}
					</a>
					<span class="text-gray-300 dark:text-gray-600">·</span>
				{/if}
				<span title={formatEpoch(assignment.due_at)}>
					{$i18n.t('Due At')}: {formatEpoch(assignment.due_at)}
					<span class={isPastDue ? 'text-rose-600 dark:text-rose-400' : 'text-[#647084]'}>
						({dayjs(assignment.due_at * 1000)
							.locale($i18n.language)
							.fromNow()})
					</span>
				</span>
				<EduBadge soft tone={isPastDue ? 'rose' : 'emerald'}>
					{isPastDue ? $i18n.t('Past Due') : $i18n.t('Ongoing')}
				</EduBadge>
			</div>

			<TeacherStatStrip items={statItems}>
				<svelte:fragment slot="footer">
					{#if item.student_count > 0}
						<div class="flex h-2 overflow-hidden rounded-full bg-[#EEF1F5] dark:bg-gray-800">
							{#each progressSegments as segment}
								{#if segment.count > 0}
									<div
										class={segment.className}
										style={`width: ${(segment.count / item.student_count) * 100}%`}
									></div>
								{/if}
							{/each}
						</div>
						<div
							class="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#647084] dark:text-gray-400"
						>
							<span>
								<span class="mr-1.5 inline-block size-2 rounded-full bg-emerald-500"></span>
								{$i18n.t('Reviewed')}
								{item.reviewed_count}
							</span>
							{#if $config?.features?.enable_education_return}
								<span>
									<span class="mr-1.5 inline-block size-2 rounded-full bg-sky-400"></span>
									{$i18n.t('Returned')}
									{item.returned_count}
								</span>
							{/if}
							<span>
								<span class="mr-1.5 inline-block size-2 rounded-full bg-amber-400"></span>
								{$i18n.t('To Review')}
								{item.pending_review_count}
							</span>
							<span>
								<span class="mr-1.5 inline-block size-2 rounded-full bg-[#CBD3DF] dark:bg-gray-600"
								></span>
								{$i18n.t('Unsubmitted')}
								{unsubmittedCount}
							</span>
						</div>
					{/if}
				</svelte:fragment>
			</TeacherStatStrip>

			<section class="{RW_PAPER_SHEET} overflow-hidden">
				<div class={RW_PANEL_HEADER}>
					<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
						{$i18n.t('Assignment Brief')}
					</h2>
					<button type="button" class={RW_LINK} on:click={() => goto(`${base}/settings`)}>
						{$i18n.t('Edit settings')}
					</button>
				</div>
				<div class="p-4 sm:p-5">
					<div class="whitespace-pre-wrap text-sm leading-6 text-[#253448] dark:text-gray-200">
						{assignment.description || $i18n.t('No description')}
					</div>
					<dl class="mt-5 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
						<div class="{RW_SUBCARD} px-3.5 py-2.5">
							<dt class="text-xs text-[#647084] dark:text-gray-400">
								{$i18n.t('Assignment type')}
							</dt>
							<dd class="mt-1 text-sm font-medium text-[#253448] dark:text-gray-100">
								{$i18n.t(taskTypeLabel(assignment.task_mode))}
							</dd>
						</div>
						<div class="{RW_SUBCARD} px-3.5 py-2.5">
							<dt class="text-xs text-[#647084] dark:text-gray-400">{$i18n.t('Rubric')}</dt>
							<dd class="mt-1 text-sm text-[#253448] dark:text-gray-100">
								{assignment.rubric_schema.criteria
									.map((criterion) => `${criterion.label} ${criterion.max_score}`)
									.join(' · ')}
								<span class="text-[#647084]">/ {assignment.score_max}</span>
							</dd>
						</div>
						{#if !isRevision(assignment.task_mode) && ($config?.features?.enable_education_coaching_styles ?? true)}
							<div class="{RW_SUBCARD} px-3.5 py-2.5">
								<dt class="text-xs text-[#647084] dark:text-gray-400">
									{$i18n.t('AI Coaching Style')}
								</dt>
								<dd class="mt-1 text-sm font-medium text-[#253448] dark:text-gray-100">
									{$i18n.t(COACHING_TITLES[assignment.coaching_style])}
								</dd>
							</div>
						{/if}
						<!-- 修订初稿作业结构上没有试读，不显示这一行，免得读成「没开」。 -->
						{#if !isRevision(assignment.task_mode)}
							<div class="{RW_SUBCARD} px-3.5 py-2.5">
								<dt class="text-xs text-[#647084] dark:text-gray-400">
									{$i18n.t('AI Reader Check Before Submitting')}
								</dt>
								<dd class="mt-1 text-sm text-[#253448] dark:text-gray-100">
									{assignment.challenge_enabled
										? $i18n.t('AI reader check on · {{count}} rounds', {
												count: assignment.challenge_rounds
											})
										: $i18n.t('AI reader check off')}
								</dd>
							</div>
						{/if}
						<div class="{RW_SUBCARD} px-3.5 py-2.5">
							<dt class="text-xs text-[#647084] dark:text-gray-400">
								{$i18n.t('Reflection Before Submitting')}
							</dt>
							<dd class="mt-1 text-sm text-[#253448] dark:text-gray-100">
								{isRevision(assignment.task_mode)
									? $i18n.t('{{count}} reflection questions', {
											count: assignment.reflection_questions?.length ?? 0
										})
									: $i18n.t('{{count}} reflection questions, plus "Did you use AI?"', {
											count: assignment.reflection_questions?.length ?? 0
										})}
							</dd>
						</div>
					</dl>
				</div>
			</section>
		{/if}
	</div>
</TeacherPageShell>
