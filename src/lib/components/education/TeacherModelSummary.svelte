<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import type { TeacherModelUsage } from '$lib/utils/teacher-writing-process';
	import { AI_STEP_TEXT } from '$lib/utils/ai-steps';
	import { RW_SUBCARD } from './authoring-styles';
	const i18n = getContext<Writable<I18nType>>('i18n');
	export let usage: TeacherModelUsage[] = [];
	$: modelIds = [...new Set(usage.flatMap((item) => item.models))];
</script>

<section
	class="{RW_SUBCARD} px-4 py-3"
	aria-label={$i18n.t('AI models used this round')}
	data-testid="round-step-models"
>
	<div class="text-sm font-medium text-[#253448] dark:text-gray-100">
		{$i18n.t('AI models used this round')}:
		<span class="break-words font-normal">
			{modelIds.length
				? modelIds.map((id) => id ?? $i18n.t('Model not recorded')).join(' / ')
				: $i18n.t('No AI model usage recorded')}
		</span>
	</div>
	{#if usage.length}
		<div class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#647084] dark:text-gray-400">
			{#each usage as item}
				<span class="min-w-0 break-words">
					{$i18n.t(AI_STEP_TEXT[item.step].title)}:
					{item.models.map((id) => id ?? $i18n.t('Model not recorded')).join(' / ')}
				</span>
			{/each}
		</div>
	{/if}
</section>
