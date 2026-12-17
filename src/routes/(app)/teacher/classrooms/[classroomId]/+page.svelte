<script lang="ts">
	import { navigateTableRow } from '$lib/utils/education-navigation';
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

	import {
		exportClassroomProgress,
		getClassroomProgress,
		getTeacherClassroomAssignments,
		regenerateClassroomInviteCode
	} from '$lib/apis/education';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import TeacherStatStrip, {
		type TeacherStatItem
	} from '$lib/components/education/TeacherStatStrip.svelte';
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	import EduActionMenu from '$lib/components/education/EduActionMenu.svelte';
	import EduBadge from '$lib/components/education/EduBadge.svelte';
	import Plus from '$lib/components/icons/Plus.svelte';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_LINK,
		RW_PANEL_HEADER,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_TABLE_HEAD,
		RW_TABLE_ROW,
		RW_WARM_STRIP
	} from '$lib/components/education/authoring-styles';
	import { classroomTabs } from '$lib/components/education/teacher-nav';
	import { formatEpoch, getClassroomDisplayName, resolveErrorMessage } from '$lib/utils/education';

	// 班级首页:此前 8 个统计数 + 3 张跳转卡 + 「作业进度」「最近作业」两份
	// 同一批作业的列表(前者还点不动)。现在是 4 个能点进去的数 + 一张作业表。
	// 邀请码只在建班初期是主角:还没学生时放大讲清楚,有学生后收成一行。

	dayjs.extend(relativeTime);

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	const classroomId = $page.params.classroomId;

	let classroom = null;
	let studentCount = 0;
	let assignments = [];
	let loading = true;
	let loadError = '';
	let showRegenerateConfirm = false;

	$: pendingCount = assignments.reduce((sum, item) => sum + item.pending_review_count, 0);
	$: returnedCount = assignments.reduce((sum, item) => sum + item.returned_count, 0);
	$: statItems = [
		{
			label: 'Students',
			value: studentCount,
			href: `/teacher/classrooms/${classroomId}/students`
		},
		{
			label: 'Assignments',
			value: assignments.length,
			href: `/teacher/assignments?classroom=${classroomId}`
		},
		{
			label: 'To Review',
			value: pendingCount,
			tone: pendingCount > 0 ? ('amber' as const) : ('default' as const),
			href: `/teacher/review?status=pending&classroom=${classroomId}`
		},
		...($config?.features?.enable_education_return
			? [
					{
						label: 'Returned',
						value: returnedCount,
						hint: 'Waiting for the student to resubmit',
						href: `/teacher/review?status=returned&classroom=${classroomId}`
					}
				]
			: [])
	] satisfies TeacherStatItem[];
	const isPastDue = (item) => item.assignment.due_at * 1000 < Date.now();

	// 没截止的按截止由近到远在前,已截止的按截止由近到远在后。
	$: sortedAssignments = [...assignments].sort((a, b) => {
		const rank = (item) => (isPastDue(item) ? 1 : 0);
		return (
			rank(a) - rank(b) ||
			(rank(a) === 0
				? a.assignment.due_at - b.assignment.due_at
				: b.assignment.due_at - a.assignment.due_at)
		);
	});

	const copyText = async (text: string, successMessage: string) => {
		try {
			await navigator.clipboard.writeText(text);
			toast.success(successMessage);
		} catch {
			toast.error(t('Failed to copy.'));
		}
	};

	const copyInviteCode = () => copyText(classroom.invite_code, t('Invite code copied.'));
	const copyInviteLink = () =>
		copyText(
			`${window.location.origin}/join?code=${encodeURIComponent(classroom.invite_code)}`,
			t('Invite link copied.')
		);

	const regenerateCode = async () => {
		try {
			const response = await regenerateClassroomInviteCode(localStorage.token, classroomId);
			classroom = response.classroom;
			toast.success(t('Invite code regenerated.'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	const downloadProgress = async () => {
		try {
			const csv = await exportClassroomProgress(localStorage.token, classroomId);
			const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
			const url = URL.createObjectURL(blob);
			const link = document.createElement('a');
			link.href = url;
			link.download = `${classroom?.name || 'classroom'}-progress.csv`;
			link.click();
			URL.revokeObjectURL(url);
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	onMount(async () => {
		try {
			const [progress, assignmentList] = await Promise.all([
				getClassroomProgress(localStorage.token, classroomId),
				getTeacherClassroomAssignments(localStorage.token, classroomId)
			]);
			classroom = progress.classroom;
			studentCount = progress.student_count;
			assignments = assignmentList ?? [];
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
	});
</script>

<TeacherPageShell
	crumbs={[{ label: $i18n.t('Classrooms'), href: '/teacher/classrooms' }]}
	title={classroom ? getClassroomDisplayName(classroom.name, t) : ''}
	tabs={classroomTabs(classroomId)}
>
	<svelte:fragment slot="nav-actions">
		{#if classroom}
			<button
				type="button"
				class={RW_BTN_PRIMARY}
				on:click={() => goto(`/teacher/assignments/new?classroomId=${classroomId}`)}
			>
				<Plus className="size-4" strokeWidth="2.5" />
				{$i18n.t('Create Assignment')}
			</button>
			<EduActionMenu
				items={[
					{ label: 'Export Progress (CSV)', onClick: downloadProgress },
					{
						label: 'Regenerate Invite Code',
						danger: true,
						onClick: () => (showRegenerateConfirm = true)
					}
				]}
			/>
		{/if}
	</svelte:fragment>

	<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
		{#if loading}
			<div class={RW_STATE_MUTED}>{$i18n.t('Loading classroom...')}</div>
		{:else if loadError}
			<div class={RW_STATE_ERROR}>{loadError}</div>
		{:else}
			{#if studentCount === 0}
				<div class="{RW_PAPER_SHEET} border-t-2 border-t-[#20406A] p-5 dark:border-t-sky-500">
					<div class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
						{$i18n.t('Invite your students')}
					</div>
					<div class="mt-1 text-sm text-[#4A596D] dark:text-gray-300">
						{$i18n.t(
							'Students enter this code when they sign up or on the join page. You can also add them yourself under Students.'
						)}
					</div>
					<div class="{RW_WARM_STRIP} mt-4 flex flex-wrap items-center gap-3 px-4 py-3">
						<div
							class="font-mono text-2xl font-semibold tracking-wider text-[#20406A] dark:text-sky-300"
						>
							{classroom.invite_code}
						</div>
						<div class="ml-auto flex flex-wrap gap-2">
							<button type="button" class={RW_BTN_SECONDARY} on:click={copyInviteCode}>
								{$i18n.t('Copy Code')}
							</button>
							<button type="button" class={RW_BTN_SECONDARY} on:click={copyInviteLink}>
								{$i18n.t('Copy Invite Link')}
							</button>
						</div>
					</div>
				</div>
			{:else}
				<div class="{RW_WARM_STRIP} flex flex-wrap items-center gap-2.5 px-3.5 py-2 text-xs">
					<span class="font-medium text-[#4A596D] dark:text-gray-300">
						{$i18n.t('Invite Code')}
					</span>
					<button
						type="button"
						class="rounded-md border border-[#DCE2E9] bg-white px-2 py-0.5 font-mono font-semibold text-[#20406A] transition hover:border-[#20406A]/50 dark:border-gray-700 dark:bg-gray-850 dark:text-sky-300"
						title={$i18n.t('Copy Code')}
						on:click={copyInviteCode}
					>
						{classroom.invite_code}
					</button>
					<button type="button" class={RW_LINK} on:click={copyInviteLink}>
						{$i18n.t('Copy Invite Link')}
					</button>
				</div>
			{/if}

			<TeacherStatStrip items={statItems} />

			<div class="{RW_PAPER_SHEET} overflow-hidden">
				<div class={RW_PANEL_HEADER}>
					<div class="flex items-center gap-2">
						<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
							{$i18n.t('Assignments')}
						</h2>
						<span class={RW_SECTION_BADGE}>{sortedAssignments.length}</span>
					</div>
				</div>
				{#if sortedAssignments.length === 0}
					<div class="px-4 py-8 text-center text-sm text-[#647084] dark:text-gray-400">
						{$i18n.t('No assignments yet.')}
					</div>
				{:else}
					<div class="overflow-x-auto">
						<table class="w-full min-w-[40rem] text-sm">
							<thead class={RW_TABLE_HEAD}>
								<tr>
									<th class="px-4 py-2.5 font-medium">{$i18n.t('Assignment')}</th>
									<th class="px-4 py-2.5 font-medium">{$i18n.t('Due At')}</th>
									<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Submitted')}</th>
									<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('To Review')}</th>
									{#if $config?.features?.enable_education_return}
										<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Returned')}</th>
									{/if}
								</tr>
							</thead>
							<tbody>
								{#each sortedAssignments as item (item.assignment.id)}
									{@const ratio =
										item.student_count > 0
											? Math.min(
													100,
													Math.round((item.submission_count / item.student_count) * 100)
												)
											: 0}
									<tr
										class="cursor-pointer {RW_TABLE_ROW} {item.assignment.hidden
											? 'bg-[#FAFBFD] text-[#647084] dark:bg-gray-900 dark:text-gray-400'
											: ''}"
										on:click={(event) =>
											navigateTableRow(event, `/teacher/assignments/${item.assignment.id}`)}
									>
										<td class="px-4 py-3">
											<a
												href={`/teacher/assignments/${item.assignment.id}`}
												class="font-medium hover:underline {item.assignment.hidden
													? 'text-[#647084] dark:text-gray-400'
													: 'text-[#253448] hover:text-[#20406A] dark:text-gray-100 dark:hover:text-sky-300'}"
											>
												{item.assignment.title}
											</a>
											{#if item.assignment.hidden}
												<EduBadge soft class="ml-2">{$i18n.t('Hidden')}</EduBadge>
											{/if}
										</td>
										<td
											class="whitespace-nowrap px-4 py-3"
											title={formatEpoch(item.assignment.due_at)}
										>
											<span
												class={!item.assignment.hidden && isPastDue(item)
													? 'text-rose-600 dark:text-rose-400'
													: 'text-[#253448] dark:text-gray-200'}
											>
												{formatEpoch(item.assignment.due_at)}
											</span>
											<span class="ml-1 text-xs text-[#647084] dark:text-gray-400">
												{dayjs(item.assignment.due_at * 1000)
													.locale($i18n.language)
													.fromNow()}
											</span>
										</td>
										<td class="px-4 py-3 text-right tabular-nums">
											<a
												href={`/teacher/assignments/${item.assignment.id}/submissions?status=unsubmitted`}
												class="inline-flex items-center justify-end gap-2 hover:underline"
												title={$i18n.t('Unsubmitted')}
											>
												<span
													class="hidden h-1.5 w-10 overflow-hidden rounded-full bg-[#EEF1F5] sm:inline-block dark:bg-gray-800"
												>
													<span
														class="block h-full rounded-full bg-[#20406A] dark:bg-sky-400"
														style={`width: ${ratio}%`}
													></span>
												</span>
												<span>{item.submission_count}/{item.student_count}</span>
											</a>
										</td>
										<td class="px-4 py-3 text-right tabular-nums">
											{#if item.pending_review_count > 0}
												<a
													href={`/teacher/assignments/${item.assignment.id}/submissions?status=pending`}
													class="font-semibold hover:underline {item.assignment.hidden
														? 'text-[#647084] dark:text-gray-400'
														: 'text-amber-600 dark:text-amber-400'}"
												>
													{item.pending_review_count}
												</a>
											{:else}
												<span class="text-gray-300 dark:text-gray-600">0</span>
											{/if}
										</td>
										{#if $config?.features?.enable_education_return}
											<td class="px-4 py-3 text-right tabular-nums">
												{#if item.returned_count > 0}
													{item.returned_count}
												{:else}
													<span class="text-gray-300 dark:text-gray-600">0</span>
												{/if}
											</td>
										{/if}
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				{/if}
			</div>
		{/if}
	</div>

	<ConfirmDialog
		bind:show={showRegenerateConfirm}
		title={$i18n.t('Regenerate Invite Code')}
		message={$i18n.t(
			'The current invite code stops working immediately and any shared invite links become invalid. Continue?'
		)}
		on:confirm={regenerateCode}
	/>
</TeacherPageShell>
