<script lang="ts">
	import { getContext } from 'svelte';

	import type { ThinkingControl, ThinkingSetting } from '$lib/apis/education';
	import { RW_LABEL, rwChoiceClass } from '$lib/components/education/authoring-styles';
	import { THINKING_SETTINGS, THINKING_SETTING_TEXT } from '$lib/utils/ai-steps';

	const i18n = getContext('i18n');

	// 辅导对话的思考档位,只在管理员下放后出现。只管辅导对话:通读与补看、读者试读、
	// 图片识别始终按管理员的设置,各班结果才可比。
	export let control: ThinkingControl;
	export let adminDefault: ThinkingSetting;
	export let value: ThinkingSetting | null = null;
	export let studentsChoose = false;
	export let disabled = false;

	$: options = [
		{
			key: null,
			label: $i18n.t('Admin default ({{level}})', {
				level: $i18n.t(THINKING_SETTING_TEXT[adminDefault])
			})
		},
		...THINKING_SETTINGS.map((setting) => ({
			key: setting,
			label: $i18n.t(THINKING_SETTING_TEXT[setting])
		}))
	];
</script>

<div data-testid="assignment-thinking" class="space-y-1.5">
	<div class={RW_LABEL}>{$i18n.t('AI thinking in the coaching chat')}</div>
	<div class="flex flex-wrap gap-2">
		{#each options as option}
			<button
				type="button"
				class={rwChoiceClass(value === option.key)}
				{disabled}
				on:click={() => (value = option.key)}
			>
				{option.label}
			</button>
		{/each}
	</div>
	<div class="text-xs text-[#647084] dark:text-gray-400">
		{$i18n.t(
			'Coaching chat only. The first read, follow-up review, reader check and image parsing follow the administrator’s settings.'
		)}
	</div>

	{#if control === 'student'}
		<label class="mt-2 flex items-start gap-2 text-xs text-[#253448] dark:text-gray-200">
			<input
				type="checkbox"
				class="mt-0.5 accent-[#20406A]"
				bind:checked={studentsChoose}
				{disabled}
			/>
			<span>
				<span class="font-medium">{$i18n.t('Let students switch thinking off')}</span>
				<span class="block text-[#647084] dark:text-gray-400">
					{$i18n.t(
						'Students get a switch in the chat: on uses the level above, off answers without thinking. Each reply records which one was used.'
					)}
				</span>
			</span>
		</label>
	{/if}
</div>
