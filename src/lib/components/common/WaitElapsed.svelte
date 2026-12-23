<script lang="ts">
	import { getContext, onDestroy } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import { waitElapsedParts, waitElapsedSeconds } from '$lib/utils/wait-elapsed';

	const i18n = getContext<Writable<I18nType>>('i18n');
	/** 这一轮等待开始的时刻（毫秒）；不传就用组件挂载时刻。 */
	export let startedAt: number | undefined = undefined;
	export let className = '';

	const mountedAt = Date.now();
	let origin = startedAt ?? mountedAt;
	// startedAt 变化（锁定不中断地切到下一次等待）时必须换起点，否则计时从旧起点一路累计。
	$: origin = startedAt ?? mountedAt;
	let now = Date.now();
	// 组件只在等待期间挂载；卸载时必须清掉定时器，不能留下泄漏的 setInterval。
	const timer = setInterval(() => (now = Date.now()), 1000);
	onDestroy(() => clearInterval(timer));

	$: elapsed = waitElapsedParts(now - origin);
	$: total = waitElapsedSeconds(now - origin);
</script>

<span
	data-testid="wait-elapsed"
	data-wait-seconds={total}
	class="text-xs text-gray-500 dark:text-gray-400 {className}"
>
	{#if elapsed.minutes > 0}
		{$i18n.t('已等待 {{minutes}} 分 {{seconds}} 秒', {
			minutes: elapsed.minutes,
			seconds: elapsed.seconds
		})}
	{:else}
		{$i18n.t('已等待 {{seconds}} 秒', { seconds: elapsed.seconds })}
	{/if}
</span>
