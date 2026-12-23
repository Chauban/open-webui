<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import WaitElapsed from '$lib/components/common/WaitElapsed.svelte';
	const i18n = getContext<Writable<I18nType>>('i18n');
	export let retrying = false;
	/** 这一轮等待开始的时刻（毫秒）；不传就用组件挂载时刻。 */
	export let startedAt: number | undefined = undefined;
	/** 传入时给出「取消等待」出口；不传就只显示进度。 */
	export let onCancel: (() => void) | null = null;
	const button =
		'rounded-lg border border-sky-300 px-3 py-1.5 text-xs font-medium hover:bg-sky-100 dark:border-sky-800 dark:hover:bg-sky-950';
</script>

<div
	role="status"
	class="my-3 flex items-center gap-3 rounded-xl bg-sky-50 p-3 text-sky-800 dark:bg-sky-950/40 dark:text-sky-200"
>
	<span
		aria-hidden="true"
		class="size-5 shrink-0 animate-spin rounded-full border-2 border-sky-200 border-t-sky-600 motion-reduce:animate-none dark:border-sky-900 dark:border-t-sky-300"
	></span>
	<div class="flex flex-col items-start gap-1">
		<p class="text-xs leading-relaxed">
			{$i18n.t(
				retrying ? '响应较慢，正在自动重试……' : 'AI 正在阅读，暂时无法编辑或提交，完成后自动恢复。'
			)}
		</p>
		<WaitElapsed {startedAt} />
		{#if onCancel}
			<button
				type="button"
				class={button}
				data-testid="reading-cancel"
				on:click={() => onCancel?.()}>{$i18n.t('取消等待')}</button
			>
		{/if}
	</div>
</div>
