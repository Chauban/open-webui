<script lang="ts">
	import { navigateTableRow } from '$lib/utils/education-navigation';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onMount } from 'svelte';
	import { get } from 'svelte/store';
	import { goto } from '$app/navigation';
	import { toast } from 'svelte-sonner';

	import { createClassroom, getTeacherClassrooms } from '$lib/apis/education';
	import Modal from '$lib/components/common/Modal.svelte';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import EduActionMenu from '$lib/components/education/EduActionMenu.svelte';
	import Plus from '$lib/components/icons/Plus.svelte';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_FIELD,
		RW_LABEL,
		RW_PANEL_HEADER,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_TABLE_HEAD,
		RW_TABLE_ROW
	} from '$lib/components/education/authoring-styles';
	import { getClassroomDisplayName, resolveErrorMessage } from '$lib/utils/education';

	// 建班一学期只做几次,不该常驻在列表上方;改成顶栏按钮 + 弹窗,列表放第一位。

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	let classrooms = [];
	let loading = true;
	let loadError = '';
	let showCreate = false;
	let classroomName = '';
	let creating = false;

	const copyText = async (text: string, successMessage: string) => {
		try {
			await navigator.clipboard.writeText(text);
			toast.success(successMessage);
		} catch {
			toast.error(t('Failed to copy.'));
		}
	};

	const loadClassrooms = async () => {
		loading = true;
		loadError = '';
		try {
			classrooms = await getTeacherClassrooms(localStorage.token);
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		} finally {
			loading = false;
		}
	};

	const submitCreateClassroom = async () => {
		const trimmedName = classroomName.trim();
		if (!trimmedName) {
			toast.error(t('Classroom name is required.'));
			return;
		}

		creating = true;
		try {
			const response = await createClassroom(localStorage.token, { name: trimmedName });
			classroomName = '';
			showCreate = false;
			toast.success(t('Classroom created.'));
			goto(`/teacher/classrooms/${response.classroom.id}`);
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			creating = false;
		}
	};

	const menuItems = (classroom) => [
		{
			label: 'Copy Code',
			onClick: () => copyText(classroom.invite_code, t('Invite code copied.'))
		},
		{
			label: 'Copy Invite Link',
			onClick: () =>
				copyText(
					`${window.location.origin}/join?code=${encodeURIComponent(classroom.invite_code)}`,
					t('Invite link copied.')
				)
		},
		{ label: 'Students', onClick: () => goto(`/teacher/classrooms/${classroom.id}/students`) },
		{
			label: 'Create Assignment',
			onClick: () => goto(`/teacher/assignments/new?classroomId=${classroom.id}`)
		}
	];

	$: totalStudents = classrooms.reduce((sum, item) => sum + (item.student_count ?? 0), 0);

	onMount(loadClassrooms);
</script>

<TeacherPageShell title={$i18n.t('Classrooms')}>
	<svelte:fragment slot="nav-actions">
		<button type="button" class={RW_BTN_PRIMARY} on:click={() => (showCreate = true)}>
			<Plus className="size-4" strokeWidth="2.5" />
			{$i18n.t('Create Classroom')}
		</button>
	</svelte:fragment>

	<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
		{#if loadError}
			<div class={RW_STATE_ERROR}>{loadError}</div>
		{:else if loading}
			<div class={RW_STATE_MUTED}>{$i18n.t('Loading classrooms...')}</div>
		{:else if classrooms.length === 0}
			<div class="{RW_PAPER_SHEET} px-6 py-10 text-center">
				<div class="text-sm text-[#647084] dark:text-gray-400">
					{$i18n.t('Create a classroom, then share its invite code with your students.')}
				</div>
				<button type="button" class="{RW_BTN_PRIMARY} mt-4" on:click={() => (showCreate = true)}>
					{$i18n.t('Create Classroom')}
				</button>
			</div>
		{:else}
			<div class="{RW_PAPER_SHEET} overflow-hidden">
				<div class={RW_PANEL_HEADER}>
					<div class="flex items-center gap-2">
						<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
							{$i18n.t('Classrooms')}
						</h2>
						<span class={RW_SECTION_BADGE}>{classrooms.length}</span>
					</div>
					<span class="text-xs tabular-nums text-[#647084] dark:text-gray-400">
						{$i18n.t('Students')}: {totalStudents}
					</span>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full min-w-[36rem] text-sm">
						<thead class={RW_TABLE_HEAD}>
							<tr>
								<th class="px-4 py-2.5 font-medium">{$i18n.t('Classroom')}</th>
								<th class="px-4 py-2.5 font-medium">{$i18n.t('Invite Code')}</th>
								<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Students')}</th>
								<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Assignments')}</th>
								<th class="w-12"></th>
							</tr>
						</thead>
						<tbody>
							{#each classrooms as item (item.classroom.id)}
								<tr
									class="cursor-pointer {RW_TABLE_ROW}"
									on:click={(event) =>
										navigateTableRow(event, `/teacher/classrooms/${item.classroom.id}`)}
								>
									<td class="px-4 py-3">
										<a
											href={`/teacher/classrooms/${item.classroom.id}`}
											class="font-medium text-[#253448] hover:text-[#20406A] hover:underline dark:text-gray-100 dark:hover:text-sky-300"
										>
											{getClassroomDisplayName(item.classroom.name, t)}
										</a>
									</td>
									<td class="px-4 py-3">
										<button
											type="button"
											class="rounded-md border border-[#E5EAF0] bg-[#FAFBFD] px-2 py-0.5 font-mono text-xs font-medium text-[#20406A] transition hover:border-[#20406A]/40 hover:bg-[#F7F3EA] dark:border-gray-700 dark:bg-gray-850 dark:text-sky-300 dark:hover:bg-gray-800"
											title={$i18n.t('Copy Code')}
											on:click|stopPropagation={() =>
												copyText(item.classroom.invite_code, t('Invite code copied.'))}
										>
											{item.classroom.invite_code}
										</button>
									</td>
									<td class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200">
										{item.student_count}
									</td>
									<td class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200">
										{item.assignment_count}
									</td>
									<td class="px-2 py-3 text-right">
										<EduActionMenu items={menuItems(item.classroom)} />
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</div>
		{/if}
	</div>

	<Modal bind:show={showCreate} size="sm" title={$i18n.t('Create Classroom')} busy={creating}>
		<form id="create-classroom-form" on:submit|preventDefault={submitCreateClassroom}>
			<label class="block">
				<span class="mb-1.5 {RW_LABEL}">{$i18n.t('Classroom name')}</span>
				<!-- svelte-ignore a11y-autofocus -->
				<input
					bind:value={classroomName}
					autofocus
					class="w-full {RW_FIELD}"
					placeholder={$i18n.t('Example: Writing and Communication, 2025 Section 2')}
				/>
			</label>
		</form>
		<svelte:fragment slot="footer">
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				disabled={creating}
				on:click={() => (showCreate = false)}>{$i18n.t('Cancel')}</button
			>
			<button type="submit" form="create-classroom-form" class={RW_BTN_PRIMARY} disabled={creating}>
				{creating ? $i18n.t('Creating...') : $i18n.t('Create Classroom')}
			</button>
		</svelte:fragment>
	</Modal>
</TeacherPageShell>
