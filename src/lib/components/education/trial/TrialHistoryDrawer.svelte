<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import type { TeachingComparisonGroup, TrialModelOption } from '$lib/apis/education/teaching';
	import Modal from '$lib/components/common/Modal.svelte';
	import EduBadge from '../EduBadge.svelte';
	import { teachingTrialStatus } from '$lib/utils/teaching-trial-status';

	const i18n = getContext('i18n');
	const dispatch = createEventDispatcher<{ select: TeachingComparisonGroup }>();

	export let show = false;
	export let groups: TeachingComparisonGroup[] = [];
	export let currentGroupId: string | null = null;
	export let models: TrialModelOption[] = [];
	export let busy = false;

	const modelName = (id: string) => models.find((m) => m.id === id)?.name ?? id;

	function groupModeLabel(group: TeachingComparisonGroup): string {
		if (group.payload.comparison_mode === 'prompts') return $i18n.t('提示词 A/B');
		if (group.payload.candidates.length > 1) return $i18n.t('多模型对比');
		return $i18n.t('单方案试教');
	}
</script>

<Modal
	bind:show
	size="md"
	title={$i18n.t('测试记录')}
	description={$i18n.t('切换回看本准备稿的历次试教结果，所有记录仅教师本人可见。')}
	bodyClassName="space-y-2.5"
>
	{#if !groups.length}
		<p class="py-8 text-center text-sm text-gray-500">
			{$i18n.t('当前还没有已执行的试教记录。')}
		</p>
	{:else}
		{#each groups as group, index}
			{@const active = group.id === currentGroupId}
			{@const readyCount = group.trials.filter((t) => teachingTrialStatus(t).status === 'ready').length}
			{@const failedCount = group.trials.filter((t) => teachingTrialStatus(t).status === 'failed').length}
			<button
				type="button"
				disabled={busy}
				on:click={() => {
					dispatch('select', group);
					show = false;
				}}
				class="w-full rounded-2xl border p-3.5 text-left transition disabled:opacity-50 {active
					? 'border-[#20406A] bg-[#F7F3EA]/70 dark:border-sky-400 dark:bg-sky-950/30'
					: 'border-[#DCE2E9] bg-white hover:border-gray-400 dark:border-gray-700 dark:bg-gray-900'}"
			>
				<div class="flex flex-wrap items-center justify-between gap-2">
					<div class="flex flex-wrap items-center gap-2">
						<span class="text-sm font-semibold text-[#253448] dark:text-gray-100">
							{$i18n.t('第 {{num}} 轮', { num: groups.length - index })}
						</span>
						<EduBadge tone={active ? 'sky' : 'gray'}>{groupModeLabel(group)}</EduBadge>
						{#if readyCount > 0}
							<EduBadge tone="emerald">
								{$i18n.t('成功 {{count}}', { count: readyCount })}
							</EduBadge>
						{/if}
						{#if failedCount > 0}
							<EduBadge tone="rose">
								{$i18n.t('失败 {{count}}', { count: failedCount })}
							</EduBadge>
						{/if}
					</div>
					<span class="text-xs text-gray-400">
						{group.created_at ? new Date(group.created_at * 1000).toLocaleString() : ''}
					</span>
				</div>
				<div class="mt-1.5 truncate text-xs text-[#647084] dark:text-gray-400">
					{group.payload.candidates
						.map(
							(c, i) =>
								`${group.payload.comparison_mode === 'prompts' ? String.fromCharCode(65 + i) + ': ' : ''}${modelName(c.model_id)}`
						)
						.join('  /  ')}
				</div>
			</button>
		{/each}
	{/if}
</Modal>
