<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import type { SavedTeachingPlan, TrialModelOption } from '$lib/apis/education/teaching';
	import Modal from '$lib/components/common/Modal.svelte';
	import EduBadge from '../EduBadge.svelte';
	import EduButton from '../EduButton.svelte';
	import { EDU_FIELD_CLASS } from '../styles';
	import { thinkingLabel } from './trial-helpers';

	const i18n = getContext('i18n');
	const t = (key: string, options?: Record<string, unknown>) => $i18n.t(key, options);
	const dispatch = createEventDispatcher<{
		load: SavedTeachingPlan;
		adopt: SavedTeachingPlan;
		rename: { plan: SavedTeachingPlan; name: string };
		remove: SavedTeachingPlan;
	}>();

	export let show = false;
	export let plans: SavedTeachingPlan[] = [];
	export let models: TrialModelOption[] = [];
	export let searchAvailable = false;
	export let published = false;
	export let busy = false;

	let expandedId: string | null = null;
	let editingId: string | null = null;
	let editName = '';

	const findModel = (id: string) => models.find((m) => m.id === id);
	const modelName = (id: string) => findModel(id)?.name ?? id;

	function startRename(plan: SavedTeachingPlan) {
		editingId = plan.id;
		editName = plan.name;
	}

	function submitRename(plan: SavedTeachingPlan) {
		if (!editName.trim()) return;
		dispatch('rename', { plan, name: editName.trim() });
		editingId = null;
	}
</script>

<Modal
	bind:show
	size="lg"
	title={$i18n.t('常用方案库')}
	description={$i18n.t('跨作业收藏的满意组合。可一键载入当前试教继续调整，或直接应用到当前作业。')}
	bodyClassName="space-y-3"
>
	{#if !plans.length}
		<div class="py-10 text-center text-sm text-gray-500">
			{$i18n.t('还没有收藏的常用方案。在试教结果满意时点击「收藏方案」即可加入这里。')}
		</div>
	{:else}
		{#each plans as plan (plan.id)}
			{@const isExpanded = expandedId === plan.id}
			<div class="space-y-3 rounded-2xl border border-[#DCE2E9] p-4 dark:border-gray-700">
				<div class="flex flex-wrap items-start justify-between gap-3">
					<div class="min-w-0 flex-1 space-y-1">
						{#if editingId === plan.id}
							<div class="flex flex-wrap items-center gap-2">
								<input
									aria-label={$i18n.t('方案名称')}
									class="min-w-[200px] flex-1 !py-1.5 {EDU_FIELD_CLASS}"
									bind:value={editName}
								/>
								<EduButton
									size="sm"
									variant="primary"
									disabled={busy || !editName.trim()}
									on:click={() => submitRename(plan)}
								>
									{$i18n.t('Save')}
								</EduButton>
								<EduButton size="sm" on:click={() => (editingId = null)}>
									{$i18n.t('Cancel')}
								</EduButton>
							</div>
						{:else}
							<div class="text-sm font-semibold text-[#253448] dark:text-gray-100">
								{plan.name}
							</div>
						{/if}

						<div class="flex flex-wrap items-center gap-2 text-xs text-[#647084] dark:text-gray-400">
							<EduBadge tone="gray">{modelName(plan.config.ai.model_id)}</EduBadge>
							<EduBadge tone="gray">
								{thinkingLabel(plan.config.ai.thinking, findModel(plan.config.ai.model_id), t)}
							</EduBadge>
							{#if searchAvailable || plan.config.ai.web_search}
								<EduBadge tone="gray">
									{$i18n.t(plan.config.ai.web_search ? '资料搜索开启' : '资料搜索关闭')}
								</EduBadge>
							{/if}
							<span>{plan.config.title}</span>
						</div>
					</div>

					<div class="flex shrink-0 flex-wrap items-center gap-2">
						<EduButton size="sm" on:click={() => (expandedId = isExpanded ? null : plan.id)}>
							{$i18n.t(isExpanded ? '收起详情' : '查看详情')}
						</EduButton>
						<EduButton size="sm" disabled={busy} on:click={() => dispatch('load', plan)}>
							{$i18n.t('载入试教')}
						</EduButton>
						<button
							type="button"
							disabled={busy || published}
							on:click={() => dispatch('adopt', plan)}
							class="inline-flex items-center justify-center rounded-full bg-[#20406A] px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-[#15314E] disabled:opacity-40 dark:bg-sky-600"
						>
							{$i18n.t('用于作业')}
						</button>
					</div>
				</div>

				{#if isExpanded}
					<div class="space-y-2 border-t border-gray-100 pt-3 text-xs dark:border-gray-800">
						{#if plan.config.description}
							<div>
								<div class="mb-1 font-medium text-gray-500">{$i18n.t('作业要求')}</div>
								<p class="whitespace-pre-wrap text-gray-700 dark:text-gray-300">
									{plan.config.description}
								</p>
							</div>
						{/if}
						<div>
							<div class="mb-1 font-medium text-gray-500">{$i18n.t('辅导提示词')}</div>
							<pre
								class="max-h-56 overflow-auto whitespace-pre-wrap rounded-xl bg-gray-50 p-3 leading-relaxed text-gray-700 dark:bg-gray-900 dark:text-gray-300"
							>{plan.config.ai.prompt}</pre>
						</div>
						<div class="flex items-center justify-end gap-2 pt-1">
							<EduButton size="sm" disabled={busy} on:click={() => startRename(plan)}>
								{$i18n.t('重命名')}
							</EduButton>
							<EduButton
								size="sm"
								variant="danger"
								disabled={busy}
								on:click={() => dispatch('remove', plan)}
							>
								{$i18n.t('Delete')}
							</EduButton>
						</div>
					</div>
				{/if}
			</div>
		{/each}
	{/if}
</Modal>
