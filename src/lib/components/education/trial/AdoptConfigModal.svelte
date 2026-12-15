<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import type { Preparation, Trial, TrialModelOption } from '$lib/apis/education/teaching';
	import Modal from '$lib/components/common/Modal.svelte';
	import EduBadge from '../EduBadge.svelte';
	import { buildAdoptDiff, thinkingLabel } from './trial-helpers';

	const i18n = getContext('i18n');
	const t = (key: string, options?: Record<string, unknown>) => $i18n.t(key, options);
	const dispatch = createEventDispatcher<{ confirm: void }>();

	export let show = false;
	export let preparation: Preparation;
	export let targetConfig: Trial['config'] | null = null;
	export let targetTitle = '';
	export let models: TrialModelOption[] = [];
	export let searchAvailable = false;
	export let includeTask = true;
	export let busy = false;
	export let error = '';

	$: isExisting = Boolean(preparation.assignment_id);
	$: effectiveIncludeTask = !isExisting && includeTask;
	$: findModel = (id: string) => models.find((m) => m.id === id);
	$: modelName = (id: string) => findModel(id)?.name ?? id;
	$: diffItems = targetConfig
		? buildAdoptDiff(preparation, targetConfig, models, effectiveIncludeTask, t)
		: [];
</script>

<Modal
	bind:show
	size="lg"
	title={$i18n.t('应用此配置到当前作业')}
	description={$i18n.t('仅更新作业草稿，正式布置或点击「应用新版本」前不会影响学生。')}
	{busy}
	bodyClassName="space-y-4"
>
	{#if targetConfig}
		<!-- 目标配置摘要条 -->
		<div
			class="flex flex-wrap items-center gap-2 rounded-2xl border border-[#DCE2E9] bg-[#F7F3EA]/65 px-4 py-3 text-xs dark:border-gray-700 dark:bg-gray-900"
		>
			{#if targetTitle}
				<span class="font-semibold text-[#20406A] dark:text-sky-300">{targetTitle}</span>
			{/if}
			<EduBadge tone="sky">{modelName(targetConfig.ai.model_id)}</EduBadge>
			<EduBadge tone="gray">
				{$i18n.t('深度思考')}：{thinkingLabel(
					targetConfig.ai.thinking,
					findModel(targetConfig.ai.model_id),
					t
				)}
			</EduBadge>
			{#if searchAvailable || targetConfig.ai.web_search}
				<EduBadge tone="gray">
					{$i18n.t(targetConfig.ai.web_search ? '资料搜索开启' : '资料搜索关闭')}
				</EduBadge>
			{/if}
		</div>

		<!-- 是否同时带回题目与要求 -->
		{#if !isExisting}
			<label
				class="flex cursor-pointer items-center gap-2.5 rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm text-[#253448] dark:border-gray-700 dark:text-gray-200"
			>
				<input type="checkbox" class="h-4 w-4 accent-[#20406A]" bind:checked={includeTask} />
				<span>{$i18n.t('同时带回试教中修改的作业题目与要求')}</span>
			</label>
		{:else}
			<p class="rounded-xl bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
				{$i18n.t('已有作业仅应用 AI 辅导配置；如需修改题目与要求，请在作业设置页上方保存。')}
			</p>
		{/if}

		<!-- 精确变更对比 -->
		{#if diffItems.length}
			<div class="space-y-3">
				<h4 class="text-xs font-semibold uppercase tracking-wide text-[#647084] dark:text-gray-400">
					{$i18n.t('将更新以下 {{count}} 项配置', { count: diffItems.length })}
				</h4>
				{#each diffItems as item}
					<div class="rounded-2xl border border-[#DCE2E9] p-3.5 dark:border-gray-700">
						<div class="mb-2 text-xs font-semibold text-[#253448] dark:text-gray-100">
							{item.label}
						</div>
						<div class="grid gap-3 md:grid-cols-2">
							<div class="space-y-1">
								<div class="text-[11px] text-gray-400">{$i18n.t('当前作业草稿')}</div>
								<div
									class="max-h-40 overflow-auto whitespace-pre-wrap rounded-xl bg-gray-50 p-2.5 text-xs text-gray-600 dark:bg-gray-900 dark:text-gray-400"
								>
									{item.before}
								</div>
							</div>
							<div class="space-y-1">
								<div class="text-[11px] font-medium text-[#20406A] dark:text-sky-300">
									{$i18n.t('即将应用')}
								</div>
								<div
									class="max-h-40 overflow-auto whitespace-pre-wrap rounded-xl border border-sky-200/70 bg-sky-50/40 p-2.5 text-xs text-[#253448] dark:border-sky-900/50 dark:bg-sky-950/20 dark:text-gray-100"
								>
									{item.after}
								</div>
							</div>
						</div>
					</div>
				{/each}
			</div>
		{:else}
			<p class="rounded-xl bg-emerald-50/70 px-3.5 py-2.5 text-xs text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300">
				{$i18n.t('所选试教配置与当前作业草稿内容一致；确认后将锁定本次试教覆盖记录并返回作业页。')}
			</p>
		{/if}

		{#if error}
			<p role="alert" class="text-sm text-red-600 dark:text-red-400">{$i18n.t(error)}</p>
		{/if}
	{/if}

	<svelte:fragment slot="footer">
		<button class="rw-dialog-button" disabled={busy} on:click={() => (show = false)}>
			{$i18n.t('Cancel')}
		</button>
		<button
			class="rw-dialog-button rw-dialog-button-primary"
			disabled={busy || !targetConfig}
			on:click={() => dispatch('confirm')}
		>
			{$i18n.t(busy ? '正在应用…' : '确认应用并返回作业')}
		</button>
	</svelte:fragment>
</Modal>
