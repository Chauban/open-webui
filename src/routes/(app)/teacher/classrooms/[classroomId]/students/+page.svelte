<script lang="ts">
	import { navigateTableRow } from '$lib/utils/education-navigation';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';
	import dayjs from '$lib/dayjs';
	import relativeTime from 'dayjs/plugin/relativeTime';

	import {
		bulkImportClassroomMembers,
		bulkRemoveClassroomMembers,
		addClassroomMember,
		getClassroomMembers,
		getTeacherClassroom,
		getTeacherClassrooms,
		removeClassroomMember,
		transferClassroomMembers
	} from '$lib/apis/education';
	import { searchUsers } from '$lib/apis/users';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	import Modal from '$lib/components/common/Modal.svelte';
	import EduActionMenu from '$lib/components/education/EduActionMenu.svelte';
	import Plus from '$lib/components/icons/Plus.svelte';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_PRIMARY_SM,
		RW_BTN_SECONDARY,
		RW_FIELD,
		RW_PANEL_HEADER,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_SUBCARD,
		RW_TABLE_HEAD,
		RW_TABLE_ROW,
		rwSegmentTab
	} from '$lib/components/education/authoring-styles';
	import { classroomTabs } from '$lib/components/education/teacher-nav';
	import { formatEpoch, getClassroomDisplayName, resolveErrorMessage } from '$lib/utils/education';

	// 名单放第一位,每人带上「交了几份、有几份待批、平均分、最近一次提交」,
	// 老师一眼看出谁掉队了;添加/批量导入是低频操作,收进弹窗。

	dayjs.extend(relativeTime);

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	const classroomId = $page.params.classroomId;

	let classroom = null;
	let members = [];
	let otherClassrooms = [];
	let loading = true;
	let loadError = '';
	let selectedIds = new Set<string>();
	let transferTargetId = '';
	let pendingRemoveId = '';
	let showRemoveConfirm = false;
	let showBulkRemoveConfirm = false;
	let showTransferConfirm = false;

	let showAdd = false;
	let addMode: 'search' | 'import' = 'search';
	let memberQuery = '';
	let searchResults = [];
	let searched = false;
	let searching = false;
	let addingStudentId = '';
	let bulkImportInput = '';
	let bulkImportResult = null;
	let importing = false;

	type SortKey = 'name' | 'submitted' | 'pending' | 'score' | 'latest';
	let sortKey: SortKey = 'name';
	let sortDesc = false;

	const COLUMNS: Array<{ key: SortKey; label: string; align: string }> = [
		{ key: 'name', label: 'Student', align: '' },
		{ key: 'submitted', label: 'Submitted', align: 'text-right' },
		{ key: 'pending', label: 'To Review', align: 'text-right' },
		{ key: 'score', label: 'Average Score (%)', align: 'text-right' },
		{ key: 'latest', label: 'Latest Submission', align: '' }
	];

	const sortValue = (item, key: SortKey) => {
		switch (key) {
			case 'submitted':
				return item.submitted_count;
			case 'pending':
				return item.pending_review_count;
			case 'score':
				return item.average_score_percent ?? -1;
			case 'latest':
				return item.latest_submitted_at ?? 0;
			default:
				return item.user_name ?? '';
		}
	};

	const setSort = (key: SortKey) => {
		if (sortKey === key) {
			sortDesc = !sortDesc;
		} else {
			sortKey = key;
			sortDesc = key !== 'name';
		}
	};

	$: sortedMembers = [...members].sort((a, b) => {
		const left = sortValue(a, sortKey);
		const right = sortValue(b, sortKey);
		const order =
			typeof left === 'string'
				? left.localeCompare(right as string)
				: (left as number) - (right as number);
		return sortDesc ? -order : order;
	});
	$: allSelected = members.length > 0 && selectedIds.size === members.length;

	const reloadMembers = async () => {
		members = await getClassroomMembers(localStorage.token, classroomId);
		const ids = new Set(members.map((item) => item.member.user_id));
		selectedIds = new Set([...selectedIds].filter((id) => ids.has(id)));
	};

	const toggleSelected = (userId: string) => {
		const next = new Set(selectedIds);
		if (next.has(userId)) next.delete(userId);
		else next.add(userId);
		selectedIds = next;
	};

	const toggleSelectAll = () => {
		selectedIds = allSelected ? new Set() : new Set(members.map((item) => item.member.user_id));
	};

	const searchStudents = async () => {
		const query = memberQuery.trim();
		if (!query) {
			searchResults = [];
			searched = false;
			return;
		}
		if (searching) return;

		searching = true;
		try {
			const result = await searchUsers(localStorage.token, query, 'name', 'asc', 1);
			const existingMemberIds = new Set(members.map((item) => item.member.user_id));
			searchResults = (result?.users ?? []).filter(
				(item) =>
					item?.role !== 'pending' &&
					item?.role !== 'admin' &&
					item?.education_role === 'student' &&
					!existingMemberIds.has(item.id)
			);
			searched = true;
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			searching = false;
		}
	};

	const addStudent = async (studentId: string) => {
		if (addingStudentId) return;

		addingStudentId = studentId;
		try {
			await addClassroomMember(localStorage.token, classroomId, {
				user_id: studentId,
				member_role: 'student'
			});
			searchResults = searchResults.filter((item) => item.id !== studentId);
			await reloadMembers();
			toast.success(t('Student added.'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			addingStudentId = '';
		}
	};

	const bulkImportStudents = async () => {
		const lines = bulkImportInput
			.split(/\r?\n/)
			.map((item) => item.trim())
			.filter(Boolean);
		if (!lines.length) {
			toast.error(t('Please enter at least one student email or ID.'));
			return;
		}
		if (importing) return;

		importing = true;
		try {
			const result = await bulkImportClassroomMembers(localStorage.token, classroomId, {
				emails: lines.filter((item) => item.includes('@')),
				user_ids: lines.filter((item) => !item.includes('@'))
			});
			bulkImportResult = result;
			await reloadMembers();
			bulkImportInput = '';
			toast.success(
				t('Bulk import summary: {{added}} added, {{skipped}} skipped, {{failed}} failed.', {
					added: result.added_count,
					skipped: result.skipped_count,
					failed: result.failed_count
				})
			);
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			importing = false;
		}
	};

	const requestRemoveStudent = (studentId: string) => {
		pendingRemoveId = studentId;
		showRemoveConfirm = true;
	};

	const removeStudent = async () => {
		if (!pendingRemoveId) return;
		try {
			await removeClassroomMember(localStorage.token, classroomId, pendingRemoveId);
			await reloadMembers();
			toast.success(t('Student removed.'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			pendingRemoveId = '';
		}
	};

	const bulkRemoveSelected = async () => {
		try {
			const result = await bulkRemoveClassroomMembers(localStorage.token, classroomId, {
				user_ids: [...selectedIds]
			});
			toast.success(t('{{count}} students removed.', { count: result.affected_count }));
			selectedIds = new Set();
			await reloadMembers();
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	const transferSelected = async () => {
		if (!transferTargetId) return;
		try {
			const result = await transferClassroomMembers(localStorage.token, classroomId, {
				user_ids: [...selectedIds],
				target_classroom_id: transferTargetId
			});
			toast.success(t('{{count}} students transferred.', { count: result.affected_count }));
			selectedIds = new Set();
			await reloadMembers();
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		}
	};

	const openAdd = (mode: 'search' | 'import') => {
		addMode = mode;
		bulkImportResult = null;
		showAdd = true;
	};

	onMount(async () => {
		try {
			const [classroomResponse] = await Promise.all([
				getTeacherClassroom(localStorage.token, classroomId),
				reloadMembers()
			]);
			classroom = classroomResponse.classroom;
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
		getTeacherClassrooms(localStorage.token)
			.then((res) => {
				otherClassrooms = (res ?? []).filter((item) => item.classroom.id !== classroomId);
				transferTargetId = otherClassrooms[0]?.classroom?.id ?? '';
			})
			.catch(() => {});
	});
</script>

<TeacherPageShell
	crumbs={[{ label: $i18n.t('Classrooms'), href: '/teacher/classrooms' }]}
	title={classroom ? getClassroomDisplayName(classroom.name, t) : ''}
	tabs={classroomTabs(classroomId)}
>
	<svelte:fragment slot="nav-actions">
		{#if classroom}
			<button type="button" class={RW_BTN_PRIMARY} on:click={() => openAdd('search')}>
				<Plus className="size-4" strokeWidth="2.5" />
				{$i18n.t('Add Student')}
			</button>
		{/if}
	</svelte:fragment>

	<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
		{#if loading}
			<div class={RW_STATE_MUTED}>{$i18n.t('Loading students...')}</div>
		{:else if loadError}
			<div class={RW_STATE_ERROR}>{loadError}</div>
		{:else if members.length === 0}
			<div class="{RW_PAPER_SHEET} px-6 py-10 text-center">
				<div class="text-sm text-[#647084] dark:text-gray-400">
					{$i18n.t('No students in this classroom yet.')}
				</div>
				<div class="mt-4 flex justify-center gap-2">
					<button type="button" class={RW_BTN_PRIMARY} on:click={() => openAdd('search')}>
						{$i18n.t('Add Student')}
					</button>
					<button type="button" class={RW_BTN_SECONDARY} on:click={() => openAdd('import')}>
						{$i18n.t('Bulk Import Students')}
					</button>
				</div>
			</div>
		{:else}
			{#if selectedIds.size > 0}
				<div
					class="flex flex-wrap items-center gap-2 rounded-xl bg-[#20406A] px-4 py-2.5 text-sm text-white shadow-sm dark:bg-sky-500 dark:text-gray-950"
				>
					<span class="mr-auto font-medium">
						{$i18n.t('{{count}} selected', { count: selectedIds.size })}
					</span>
					{#if otherClassrooms.length > 0}
						<select
							class="rounded-lg border border-white/30 bg-white/10 px-2.5 py-1 text-xs outline-none dark:border-gray-900/30"
							aria-label={$i18n.t('Transfer Selected')}
							bind:value={transferTargetId}
						>
							{#each otherClassrooms as item}
								<option value={item.classroom.id} class="text-gray-900">
									{getClassroomDisplayName(item.classroom.name, t)}
								</option>
							{/each}
						</select>
						<button
							type="button"
							class="rounded-lg border border-white/30 px-3 py-1 text-xs font-medium transition hover:bg-white/15 dark:border-gray-900/30"
							on:click={() => (showTransferConfirm = true)}
						>
							{$i18n.t('Transfer Selected')}
						</button>
					{/if}
					<button
						type="button"
						class="rounded-lg bg-rose-600 px-3 py-1 text-xs font-medium text-white transition hover:bg-rose-700"
						on:click={() => (showBulkRemoveConfirm = true)}
					>
						{$i18n.t('Remove Selected')}
					</button>
					<button
						type="button"
						class="px-2 py-1 text-xs opacity-80 hover:opacity-100"
						on:click={() => (selectedIds = new Set())}
					>
						{$i18n.t('Cancel')}
					</button>
				</div>
			{/if}

			<div class="{RW_PAPER_SHEET} overflow-hidden">
				<div class={RW_PANEL_HEADER}>
					<div class="flex items-center gap-2">
						<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
							{$i18n.t('Students')}
						</h2>
						<span class={RW_SECTION_BADGE}>{members.length}</span>
					</div>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full min-w-[44rem] text-sm">
						<thead class={RW_TABLE_HEAD}>
							<tr>
								<th class="w-10 pl-4">
									<input
										type="checkbox"
										class="accent-[#20406A] dark:accent-sky-400"
										aria-label={$i18n.t('Select All')}
										checked={allSelected}
										on:change={toggleSelectAll}
									/>
								</th>
								{#each COLUMNS as column}
									<th
										class="px-4 py-2.5 font-medium {column.align}"
										aria-sort={sortKey === column.key
											? sortDesc
												? 'descending'
												: 'ascending'
											: 'none'}
									>
										<button
											type="button"
											class="inline-flex items-center gap-1 hover:text-[#20406A] dark:hover:text-gray-100"
											on:click={() => setSort(column.key)}
										>
											{$i18n.t(column.label)}
											{#if sortKey === column.key}
												<span aria-hidden="true">{sortDesc ? '↓' : '↑'}</span>
											{/if}
										</button>
									</th>
								{/each}
								<th class="w-12"></th>
							</tr>
						</thead>
						<tbody>
							{#each sortedMembers as member (member.member.user_id)}
								{@const profileHref = `/teacher/classrooms/${classroomId}/students/${member.member.user_id}`}
								<tr
									class="cursor-pointer {RW_TABLE_ROW}"
									on:click={(event) => navigateTableRow(event, profileHref)}
								>
									<!-- svelte-ignore a11y-click-events-have-key-events a11y-no-noninteractive-element-interactions -->
									<td class="pl-4" on:click|stopPropagation>
										<input
											type="checkbox"
											class="accent-[#20406A] dark:accent-sky-400"
											aria-label={member.user_name}
											checked={selectedIds.has(member.member.user_id)}
											on:change={() => toggleSelected(member.member.user_id)}
										/>
									</td>
									<td class="px-4 py-3">
										<a
											href={profileHref}
											class="font-medium text-[#253448] hover:text-[#20406A] hover:underline dark:text-gray-100 dark:hover:text-sky-300"
										>
											{member.user_name}
										</a>
										<div class="truncate text-xs text-[#647084] dark:text-gray-400">
											{member.user_email ?? ''}
										</div>
									</td>
									<td
										class="px-4 py-3 text-right tabular-nums {member.submitted_count <
										member.assignment_count
											? 'text-rose-600 dark:text-rose-400'
											: 'text-[#253448] dark:text-gray-200'}"
									>
										{member.submitted_count}/{member.assignment_count}
									</td>
									<td class="px-4 py-3 text-right tabular-nums">
										{#if member.pending_review_count > 0}
											<span class="font-semibold text-amber-600 dark:text-amber-400">
												{member.pending_review_count}
											</span>
										{:else}
											<span class="text-gray-300 dark:text-gray-600">0</span>
										{/if}
									</td>
									<td class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200">
										{member.average_score_percent !== null &&
										member.average_score_percent !== undefined
											? `${member.average_score_percent}%`
											: '—'}
									</td>
									<td
										class="whitespace-nowrap px-4 py-3 text-[#4A596D] dark:text-gray-300"
										title={member.latest_submitted_at
											? formatEpoch(member.latest_submitted_at)
											: ''}
									>
										{member.latest_submitted_at
											? dayjs(member.latest_submitted_at * 1000)
													.locale($i18n.language)
													.fromNow()
											: '—'}
									</td>
									<td class="px-2 py-3 text-right">
										<EduActionMenu
											items={[
												{ label: 'Growth Profile', onClick: () => goto(profileHref) },
												{
													label: 'Remove from Classroom',
													danger: true,
													onClick: () => requestRemoveStudent(member.member.user_id)
												}
											]}
										/>
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</div>
			<div class="text-xs text-[#647084] dark:text-gray-400">
				{$i18n.t(
					'Each student can be in only one classroom. A student already in another classroom must be removed there first; you can transfer students between your own classrooms, and an administrator can transfer across teachers.'
				)}
			</div>
		{/if}
	</div>

	<Modal
		bind:show={showAdd}
		size="sm"
		title={$i18n.t('Add Student')}
		busy={importing || addingStudentId !== ''}
	>
		<div
			class="inline-flex rounded-lg border border-[#DCE2E9] bg-[#F7F3EA]/75 p-0.5 dark:border-gray-700 dark:bg-gray-850"
		>
			<button
				type="button"
				class={rwSegmentTab(addMode === 'search')}
				on:click={() => (addMode = 'search')}
			>
				{$i18n.t('Search')}
			</button>
			<button
				type="button"
				class={rwSegmentTab(addMode === 'import')}
				on:click={() => (addMode = 'import')}
			>
				{$i18n.t('Bulk Import Students')}
			</button>
		</div>

		{#if addMode === 'search'}
			<form class="mt-4 flex gap-2" on:submit|preventDefault={searchStudents}>
				<!-- svelte-ignore a11y-autofocus -->
				<input
					bind:value={memberQuery}
					autofocus
					class="min-w-0 flex-1 {RW_FIELD}"
					placeholder={$i18n.t('Search by student name or email')}
				/>
				<button type="submit" class={RW_BTN_PRIMARY} disabled={searching}>
					{searching ? $i18n.t('Searching...') : $i18n.t('Search')}
				</button>
			</form>
			{#if searchResults.length > 0}
				<div class="mt-3 max-h-72 space-y-2 overflow-y-auto">
					{#each searchResults as candidate}
						<div class="{RW_SUBCARD} flex items-center justify-between gap-3 px-3.5 py-2.5 text-sm">
							<div class="min-w-0">
								<div class="truncate font-medium text-[#253448] dark:text-gray-100">
									{candidate.name}
								</div>
								<div class="truncate text-xs text-[#647084] dark:text-gray-400">
									{candidate.email}
								</div>
							</div>
							<button
								type="button"
								class={RW_BTN_PRIMARY_SM}
								disabled={addingStudentId !== ''}
								on:click={() => addStudent(candidate.id)}
							>
								{addingStudentId === candidate.id ? $i18n.t('Adding...') : $i18n.t('Add')}
							</button>
						</div>
					{/each}
				</div>
			{:else if searched}
				<div class="mt-3 text-sm text-[#647084] dark:text-gray-400">
					{$i18n.t('No matching students who can be added.')}
				</div>
			{/if}
		{:else}
			<textarea
				bind:value={bulkImportInput}
				class="mt-4 min-h-32 w-full {RW_FIELD}"
				placeholder={$i18n.t('Enter one student email or user ID per line')}
			></textarea>
			<div class="mt-3 flex justify-end">
				<button
					type="button"
					class={RW_BTN_PRIMARY}
					disabled={importing}
					on:click={bulkImportStudents}
				>
					{importing ? $i18n.t('Importing...') : $i18n.t('Import')}
				</button>
			</div>
			{#if bulkImportResult && (bulkImportResult.failed_users?.length || bulkImportResult.skipped_users?.length)}
				<div class="mt-4 max-h-60 space-y-3 overflow-y-auto">
					{#if bulkImportResult.failed_users?.length}
						<div
							class="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm dark:border-rose-900 dark:bg-rose-950/40"
						>
							<div class="mb-2 text-xs font-semibold text-rose-600 dark:text-rose-400">
								{$i18n.t('Failed')} ({bulkImportResult.failed_users.length})
							</div>
							<div class="space-y-1 text-sm text-rose-700 dark:text-rose-300">
								{#each bulkImportResult.failed_users as failure}
									<div>{failure.value} — {$i18n.t(failure.reason)}</div>
								{/each}
							</div>
						</div>
					{/if}
					{#if bulkImportResult.skipped_users?.length}
						<div
							class="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-3 text-sm dark:border-amber-900 dark:bg-amber-950/40"
						>
							<div class="mb-2 text-xs font-semibold text-amber-600 dark:text-amber-400">
								{$i18n.t('Skipped (already in this classroom)')} ({bulkImportResult.skipped_users
									.length})
							</div>
							<div class="space-y-1 text-sm text-amber-700 dark:text-amber-300">
								{#each bulkImportResult.skipped_users as skipped}
									<div>{skipped}</div>
								{/each}
							</div>
						</div>
					{/if}
				</div>
			{/if}
		{/if}

		<svelte:fragment slot="footer">
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				disabled={importing || addingStudentId !== ''}
				on:click={() => (showAdd = false)}>{$i18n.t('Done')}</button
			>
		</svelte:fragment>
	</Modal>

	<ConfirmDialog
		confirmLabel={$i18n.t('Remove')}
		variant="danger"
		bind:show={showRemoveConfirm}
		title={$i18n.t('Remove Student')}
		message={$i18n.t(
			'Remove this student from the classroom? Their submissions stay with this classroom and remain visible to you; their growth profile moves with them.'
		)}
		on:confirm={removeStudent}
	/>

	<ConfirmDialog
		confirmLabel={$i18n.t('Remove')}
		variant="danger"
		bind:show={showBulkRemoveConfirm}
		title={$i18n.t('Remove Selected Students')}
		message={$i18n.t(
			'Remove {{count}} selected students from the classroom? Their submissions stay with this classroom and remain visible to you; their growth profiles move with them.',
			{ count: selectedIds.size }
		)}
		on:confirm={bulkRemoveSelected}
	/>

	<ConfirmDialog
		bind:show={showTransferConfirm}
		title={$i18n.t('Transfer Selected Students')}
		message={$i18n.t(
			'Transfer {{count}} selected students to the chosen classroom? Their submissions stay with this classroom and remain visible to you; their growth profiles move with them.',
			{ count: selectedIds.size }
		)}
		on:confirm={transferSelected}
	/>
</TeacherPageShell>
