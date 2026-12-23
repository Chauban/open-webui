<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import ReadingProgress from './ReadingProgress.svelte';
	export let locked = false;
	export let showProgress = true;
	export let retrying = false;
	// 看门狗判定「阅读可能卡住」后由父组件打开。恢复控件放在 inert 容器之外，锁定时也点得到。
	export let stuck = false;
	export let onReread: () => void = () => {};
	export let onRefresh: () => void = () => {};
	/** 这一轮等待开始的时刻（毫秒），用于实时显示已等待时间。 */
	export let startedAt: number | undefined = undefined;
	/** 传入时在锁定遮罩上给出「取消等待」出口；遮罩在 inert 容器之外，锁定时也点得到。 */
	export let onCancel: (() => void) | null = null;
	const i18n = getContext<Writable<I18nType>>('i18n');
	const button =
		'rounded-lg border border-amber-300 px-3 py-1.5 text-xs font-medium hover:bg-amber-100 dark:border-amber-800 dark:hover:bg-amber-950';
</script>

<div class="relative flex min-h-0 flex-1 flex-col" aria-busy={locked}>
	<div class="flex min-h-0 flex-1 flex-col" inert={locked}>
		<slot />
	</div>
	{#if locked}
		<div
			class="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-white/75 px-6 backdrop-blur-[2px] dark:bg-gray-900/80"
		>
			{#if showProgress}<ReadingProgress {retrying} {startedAt} {onCancel} />{/if}
			{#if !showProgress && onCancel}
				<button
					type="button"
					class={button}
					data-testid="reading-cancel"
					on:click={() => onCancel?.()}>{$i18n.t('取消等待')}</button
				>
			{/if}
		</div>
	{/if}
	{#if locked && stuck}
		<div
			role="alert"
			data-testid="reading-lock-recovery"
			class="relative z-30 m-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950 dark:border-amber-900 dark:bg-gray-850 dark:text-amber-100"
		>
			<p class="font-medium">{$i18n.t('AI 阅读可能卡住了。')}</p>
			<p class="mt-1 text-xs">
				{$i18n.t('重新打开作业即可继续；如果需要重交初稿，可以先撤回初稿。')}
			</p>
			<div class="mt-2 flex flex-wrap gap-2">
				<button class={button} on:click={onReread}>{$i18n.t('重新读取')}</button>
				<button class={button} on:click={onRefresh}>{$i18n.t('刷新状态')}</button>
			</div>
		</div>
	{/if}
</div>
