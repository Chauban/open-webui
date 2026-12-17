<script lang="ts">
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	let confirmation: ConfirmDialog;
	import { navigateTableRow } from '$lib/utils/education-navigation';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/stores';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';
	import dayjs from '$lib/dayjs';
	import relativeTime from 'dayjs/plugin/relativeTime';

	import {
		getTeacherAssignments,
		getTeacherClassrooms,
		setAssignmentVisibility
	} from '$lib/apis/education';
	import { teachingApi, type Preparation } from '$lib/apis/education/teaching';
	import { user } from '$lib/stores';
	import { localDrafts, removeLocalDraft, type DraftBackup } from '$lib/utils/preparation-autosave';
	let preparations: Preparation[] = [];
	let backups: DraftBackup[] = [];
	let deletingDraft = '';
	$: draftRows = [
		...backups.map((backup) => ({
			id: backup.id,
			assignment_id: backup.assignmentId,
			payload: backup.payload,
			local: true,
			server: preparations.find((p) => p.id === backup.id)
		})),
		...preparations
			.filter((p) => !p.published && !backups.some((b) => b.id === p.id))
			.map((p) => ({ ...p, local: false, server: p }))
	].filter(
		(p) =>
			(selectedClassroom === 'all' ||
				p.payload.assignment.classroom_ids.includes(selectedClassroom)) &&
			(!keyword.trim() ||
				p.payload.assignment.title.toLowerCase().includes(keyword.trim().toLowerCase()))
	);
	async function deleteDraft(item: (typeof draftRows)[number]) {
		if (deletingDraft) return;
		if (
			!(await confirmation.ask({
				title: t('删除这份草稿？'),
				message: t('草稿删除后无法恢复，试教记录和已保存方案会保留。'),
				confirmLabel: t('Delete'),
				variant: 'danger'
			}))
		)
			return;
		deletingDraft = item.id;
		try {
			// A first save may have committed even if this browser did not receive its response.
			let saved = item.server;
			if (!saved) {
				try {
					saved = await teachingApi<Preparation>(`/teacher/teaching-preparations/${item.id}`);
				} catch (error) {
					if ((error as { status?: number }).status !== 404) throw error;
				}
			}
			if (saved)
				await teachingApi(
					`/teacher/teaching-preparations/${item.id}?expected_revision=${saved.revision}`,
					'DELETE'
				);
			removeLocalDraft($user!.id, item.id);
			preparations = preparations.filter((p) => p.id !== item.id);
			backups = backups.filter((p) => p.id !== item.id);
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			deletingDraft = '';
		}
	}
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import EduActionMenu from '$lib/components/education/EduActionMenu.svelte';
	import Plus from '$lib/components/icons/Plus.svelte';
	import {
		RW_BTN_DANGER_SM,
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_FILTER_FIELD,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_TABLE_HEAD,
		RW_TABLE_ROW,
		RW_WARM_STRIP
	} from '$lib/components/education/authoring-styles';
	import { formatEpoch, getClassroomDisplayName, resolveErrorMessage } from '$lib/utils/education';

	// 作业列表:整行进入作业,每行只露「截止 · 已交 x/y · 待批改 n」这三个要处理的数,
	// 次要操作收进「⋯」。班级页的「本班作业」也落到这里(?classroom=),不再单独一页。

	dayjs.extend(relativeTime);

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	let assignments = [];
	let classrooms = [];
	let loading = true;
	let loadError = '';
	let selectedClassroom = $page.url.searchParams.get('classroom') || 'all';
	let selectedStatus = 'all';
	let sortBy = 'due';
	let keyword = '';
	let updatingVisibility = new Set<string>();
	$: assignmentGroups = [
		{
			hidden: false,
			label: 'Assignments Shown to Students',
			items: filteredAssignments.filter((item) => !item.assignment.hidden)
		},
		{
			hidden: true,
			label: 'Hidden Assignments',
			items: filteredAssignments.filter((item) => item.assignment.hidden)
		}
	];

	const toggleVisibility = async (assignment) => {
		if (updatingVisibility.has(assignment.id)) return;
		updatingVisibility.add(assignment.id);
		try {
			const updated = await setAssignmentVisibility(
				localStorage.token,
				assignment.id,
				!assignment.hidden
			);
			assignments = assignments.map((item) =>
				item.assignment.id === updated.id ? { ...item, assignment: updated } : item
			);
			toast.success(t(updated.hidden ? 'Assignment hidden.' : 'Assignment visible to students.'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			updatingVisibility.delete(assignment.id);
		}
	};

	const isPastDue = (item) => (item.assignment.due_at ?? 0) * 1000 < Date.now();

	// 默认顺序:还没截止的按截止由近到远在前,已截止的按截止由近到远在后。
	const dueOrder = (item) => {
		const due = item.assignment.due_at ?? 0;
		return isPastDue(item) ? [1, -due] : [0, due];
	};

	$: filteredAssignments = assignments
		.filter((item) => {
			const matchesClassroom =
				selectedClassroom === 'all' || item.classroom?.id === selectedClassroom;
			const normalizedKeyword = keyword.trim().toLowerCase();
			const matchesKeyword =
				!normalizedKeyword ||
				item.assignment.title.toLowerCase().includes(normalizedKeyword) ||
				(item.assignment.description ?? '').toLowerCase().includes(normalizedKeyword);
			const matchesStatus =
				selectedStatus === 'all' ||
				(selectedStatus === 'active' && !isPastDue(item)) ||
				(selectedStatus === 'past_due' && isPastDue(item)) ||
				(selectedStatus === 'needs_review' && item.pending_review_count > 0);
			return matchesClassroom && matchesKeyword && matchesStatus;
		})
		.sort((a, b) => {
			if (sortBy === 'pending') return b.pending_review_count - a.pending_review_count;
			if (sortBy === 'latest') return (b.latest_submission_at ?? 0) - (a.latest_submission_at ?? 0);
			const [groupA, keyA] = dueOrder(a);
			const [groupB, keyB] = dueOrder(b);
			return groupA - groupB || keyA - keyB;
		});

	const copyWriteLink = async (assignmentId: string) => {
		const link = `${window.location.origin}/assignments/${assignmentId}/write`;
		try {
			await navigator.clipboard.writeText(link);
			toast.success(t('Write link copied.'));
		} catch {
			toast.error(t('Failed to copy write link.'));
		}
	};

	const menuItems = (assignment) => {
		const assignmentId = assignment.id;
		return [
			{
				label: assignment.hidden ? 'Show Assignment' : 'Hide Assignment',
				onClick: () => toggleVisibility(assignment)
			},
			{ label: 'Copy Student Link', onClick: () => copyWriteLink(assignmentId) },
			{
				label: 'Duplicate as New Assignment',
				onClick: () => goto(`/teacher/assignments/new?from=${assignmentId}`)
			},
			{
				label: 'Assignment Analysis',
				onClick: () => goto(`/teacher/assignments/${assignmentId}/dashboard`)
			},
			{ label: 'Settings', onClick: () => goto(`/teacher/assignments/${assignmentId}/settings`) }
		];
	};

	onMount(async () => {
		backups = localDrafts($user!.id);
		try {
			preparations = await teachingApi<Preparation[]>('/teacher/teaching-preparations');
			[assignments, classrooms] = await Promise.all([
				getTeacherAssignments(localStorage.token),
				getTeacherClassrooms(localStorage.token)
			]);
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
	});
</script>

<TeacherPageShell title={$i18n.t('Assignments')}>
	<svelte:fragment slot="nav-actions">
		<button
			type="button"
			class={RW_BTN_PRIMARY}
			on:click={() =>
				goto(
					selectedClassroom === 'all'
						? '/teacher/assignments/new'
						: `/teacher/assignments/new?classroomId=${selectedClassroom}`
				)}
		>
			<Plus className="size-4" strokeWidth="2.5" />
			{$i18n.t('New Assignment')}
		</button>
	</svelte:fragment>

	<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
		{#if draftRows.length}
			<section class="{RW_WARM_STRIP} rounded-xl p-4">
				<div class="flex flex-wrap items-center justify-between gap-2">
					<div class="flex items-center gap-2">
						<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
							{$i18n.t('草稿')}
						</h2>
						<span class={RW_SECTION_BADGE}>{draftRows.length}</span>
					</div>
					<p class="text-xs text-[#647084] dark:text-gray-400">
						{$i18n.t('尚未布置给学生，可继续编辑。')}
					</p>
				</div>
				<div class="mt-3 divide-y divide-[#E5DEC9]/75 dark:divide-gray-700/70">
					{#each draftRows as preparation (preparation.id)}
						<div
							class="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-1 last:pb-0"
						>
							<div class="min-w-0">
								<p class="break-words text-sm font-medium text-[#253448] dark:text-gray-100">
									{preparation.payload.assignment.title || $i18n.t('未命名作业')}
								</p>
								<p class="text-xs text-[#647084] dark:text-gray-400">
									{$i18n.t(
										preparation.local
											? '此浏览器有待同步内容'
											: preparation.assignment_id
												? '辅导调整草稿'
												: '草稿'
									)}
								</p>
							</div>
							<div class="flex shrink-0 items-center gap-2">
								<a
									class={RW_BTN_SECONDARY}
									href={preparation.assignment_id
										? `/teacher/assignments/${preparation.assignment_id}/settings?preparation=${preparation.id}`
										: `/teacher/assignments/new?preparation=${preparation.id}`}
									>{$i18n.t('继续编辑')}</a
								>
								<button
									type="button"
									class={RW_BTN_DANGER_SM}
									disabled={!!deletingDraft}
									on:click={() => deleteDraft(preparation)}>{$i18n.t('Delete')}</button
								>
							</div>
						</div>
					{/each}
				</div>
			</section>
		{/if}
		<div class="{RW_PAPER_SHEET} flex flex-wrap items-center gap-2 p-2.5">
			<select
				class={RW_FILTER_FIELD}
				aria-label={$i18n.t('Classroom')}
				bind:value={selectedClassroom}
			>
				<option value="all">{$i18n.t('All Classrooms')}</option>
				{#each classrooms as item}
					<option value={item.classroom.id}
						>{getClassroomDisplayName(item.classroom.name, t)}</option
					>
				{/each}
			</select>
			<select class={RW_FILTER_FIELD} aria-label={$i18n.t('Status')} bind:value={selectedStatus}>
				<option value="all">{$i18n.t('All')}</option>
				<option value="active">{$i18n.t('Ongoing')}</option>
				<option value="past_due">{$i18n.t('Past Due')}</option>
				<option value="needs_review">{$i18n.t('Has submissions to review')}</option>
			</select>
			<select class={RW_FILTER_FIELD} aria-label={$i18n.t('Sort')} bind:value={sortBy}>
				<option value="due">{$i18n.t('Sort by Due Time')}</option>
				<option value="pending">{$i18n.t('Sort by To Review')}</option>
				<option value="latest">{$i18n.t('Sort by Latest Submission')}</option>
			</select>
			<input
				bind:value={keyword}
				class="{RW_FILTER_FIELD} min-w-48 flex-1"
				placeholder={$i18n.t('Search assignments')}
			/>
		</div>

		{#if loadError}
			<div class={RW_STATE_ERROR}>{loadError}</div>
		{:else if loading}
			<div class={RW_STATE_MUTED}>{$i18n.t('Loading assignments...')}</div>
		{:else if filteredAssignments.length === 0}
			<div class={RW_STATE_MUTED}>
				{assignments.length === 0
					? $i18n.t('No assignments yet.')
					: $i18n.t('No assignments match the current filters.')}
			</div>
		{:else}
			{#each assignmentGroups as group}
				{#if group.items.length > 0}
					<section class="space-y-2.5" aria-label={$i18n.t(group.label)}>
						<div class="flex items-center gap-2">
							<h2 class="text-xs font-semibold tracking-wide text-[#4A596D] dark:text-gray-400">
								{$i18n.t(group.label)}
							</h2>
							<span class={RW_SECTION_BADGE}>{group.items.length}</span>
						</div>
						<div class="{RW_PAPER_SHEET} overflow-hidden">
							<div class="overflow-x-auto">
								<table class="w-full min-w-[44rem] text-sm">
									<thead class={RW_TABLE_HEAD}>
										<tr>
											<th class="px-4 py-2.5 font-medium">{$i18n.t('Assignment')}</th>
											<th class="px-4 py-2.5 font-medium">{$i18n.t('Due At')}</th>
											<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Submitted')}</th>
											<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('To Review')}</th>
											<th class="w-12"></th>
										</tr>
									</thead>
									<tbody>
										{#each group.items as item (item.assignment.id)}
											{@const ratio =
												item.student_count > 0
													? Math.min(
															100,
															Math.round((item.submission_count / item.student_count) * 100)
														)
													: 0}
											<tr
												class="cursor-pointer {RW_TABLE_ROW} {group.hidden
													? 'bg-[#FAFBFD] text-[#647084] dark:bg-gray-900 dark:text-gray-400'
													: ''}"
												on:click={(event) =>
													navigateTableRow(event, `/teacher/assignments/${item.assignment.id}`)}
											>
												<td class="px-4 py-3">
													<a
														href={`/teacher/assignments/${item.assignment.id}`}
														class="font-medium hover:underline {group.hidden
															? 'text-[#647084] dark:text-gray-400'
															: 'text-[#253448] hover:text-[#20406A] dark:text-gray-100 dark:hover:text-sky-300'}"
													>
														{item.assignment.title}
													</a>
													<div class="mt-0.5 text-xs text-[#647084] dark:text-gray-400">
														{item.classroom
															? getClassroomDisplayName(item.classroom.name, t)
															: t('Unknown')}
													</div>
												</td>
												<td
													class="whitespace-nowrap px-4 py-3"
													title={formatEpoch(item.assignment.due_at)}
												>
													<div
														class={!group.hidden && isPastDue(item)
															? 'text-rose-600 dark:text-rose-400'
															: 'text-[#253448] dark:text-gray-200'}
													>
														{formatEpoch(item.assignment.due_at)}
													</div>
													<div class="text-xs text-[#647084] dark:text-gray-400">
														{dayjs(item.assignment.due_at * 1000)
															.locale($i18n.language)
															.fromNow()}
													</div>
												</td>
												<td
													class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200"
												>
													<div class="inline-flex items-center justify-end gap-2">
														<div
															class="hidden h-1.5 w-10 overflow-hidden rounded-full bg-[#EEF1F5] sm:block dark:bg-gray-800"
														>
															<div
																class="h-full rounded-full bg-[#20406A] dark:bg-sky-400"
																style={`width: ${ratio}%`}
															></div>
														</div>
														<span>{item.submission_count}/{item.student_count}</span>
													</div>
												</td>
												<td class="px-4 py-3 text-right tabular-nums">
													{#if item.pending_review_count > 0}
														<a
															href={`/teacher/assignments/${item.assignment.id}/submissions?status=pending`}
															class="inline-flex min-w-6 items-center justify-center rounded-md px-1.5 py-0.5 text-xs font-semibold hover:underline {group.hidden
																? 'bg-gray-100 text-[#647084] dark:bg-gray-800 dark:text-gray-400'
																: 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300'}"
														>
															{item.pending_review_count}
														</a>
													{:else}
														<span class="text-gray-300 dark:text-gray-600">0</span>
													{/if}
												</td>
												<td class="px-2 py-3 text-right">
													<EduActionMenu items={menuItems(item.assignment)} />
												</td>
											</tr>
										{/each}
									</tbody>
								</table>
							</div>
						</div>
					</section>
				{/if}
			{/each}
		{/if}
	</div>
</TeacherPageShell>

<ConfirmDialog bind:this={confirmation} />
