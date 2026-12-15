<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import { RW_BTN_PRIMARY, RW_BTN_SECONDARY, RW_FIELD } from '../authoring-styles';
	import { QUICK_STUDENT_PROMPTS, type TrialLane } from './trial-helpers';

	const i18n = getContext('i18n');
	const dispatch = createEventDispatcher<{
		send: void;
		openSample: void;
	}>();

	export let message = '';
	export let recipient = 'all';
	export let lanes: TrialLane[] = [];
	export let laneTitle: (lane: TrialLane) => string = () => '';
	export let comparisonMode: 'models' | 'prompts' = 'models';
	export let showRecipientPicker = false;
	export let showSampleButton = false;
	export let sampleChanged = false;
	export let dirty = false;
	export let targetBusy = false;
	export let saving = false;
	export let hasTargets = false;

	$: canSend =
		!targetBusy && !saving && !dirty && hasTargets && (message.trim().length > 0 || sampleChanged);

	$: hint = dirty
		? $i18n.t('AI 配置已修改，请先用新配置重新测试，或还原配置后继续交流。')
		: targetBusy
			? $i18n.t('所选模型正在生成，请等待完成或停止生成。')
			: !hasTargets
				? $i18n.t('请先完成一次初读，再扮演学生继续追问或改稿复看。')
				: sampleChanged && !message.trim()
					? $i18n.t('样稿已修改，直接点击「发送复看」即可请 AI 看看这次修改，也可以输入具体问题。')
					: sampleChanged
						? $i18n.t('发送时，AI 会一并读取修改后的样稿。')
						: '';

	function handleKeydown(event: KeyboardEvent) {
		if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
			event.preventDefault();
			if (canSend) dispatch('send');
		}
	}
</script>

<div
	class="space-y-2.5 border-t border-[#DCE2E9] bg-white p-3.5 sm:p-4 dark:border-gray-800 dark:bg-gray-900"
>
	<!-- 快捷模拟学生话术 + 对比模式样稿按钮 -->
	<div class="flex flex-wrap items-center justify-between gap-2">
		<div class="flex flex-wrap items-center gap-1.5">
			<span class="text-[11px] text-gray-400">{$i18n.t('常用追问：')}</span>
			{#each QUICK_STUDENT_PROMPTS as question}
				<button
					type="button"
					disabled={!hasTargets || dirty}
					on:click={() => (message = question)}
					class="rounded-md border border-[#E5EAF0] bg-[#FAFBFD] px-2.5 py-1 text-xs text-[#4A596D] transition hover:border-[#20406A]/50 hover:text-[#20406A] disabled:cursor-not-allowed disabled:opacity-45 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-300"
				>
					{$i18n.t(question)}
				</button>
			{/each}
		</div>

		{#if showSampleButton}
			<button
				type="button"
				on:click={() => dispatch('openSample')}
				class={sampleChanged
					? 'inline-flex items-center gap-1.5 rounded-lg border border-sky-300 bg-sky-50 px-3 py-1.5 text-xs font-medium text-sky-800 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-300'
					: RW_BTN_SECONDARY}
			>
				<span>{$i18n.t(sampleChanged ? '样稿已修改 · 查看/编辑' : '查看/修改样稿')}</span>
			</button>
		{/if}
	</div>

	<!-- 提示条（如样稿改动或配置变更） -->
	{#if hint}
		<p
			id="trial-send-hint"
			aria-live="polite"
			class="rounded-lg px-3 py-1.5 text-xs {dirty
				? 'bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300'
				: sampleChanged
					? 'bg-sky-50 text-sky-800 dark:bg-sky-950/40 dark:text-sky-300'
					: 'bg-[#FAFBFD] text-gray-500 dark:bg-gray-850 dark:text-gray-400'}"
		>
			{hint}
		</p>
	{/if}

	<!-- 输入区 + 目标选择 + 发送 -->
	<div class="flex flex-col gap-2 sm:flex-row sm:items-end">
		{#if showRecipientPicker && lanes.length > 1}
			<label class="shrink-0 space-y-1">
				<span class="sr-only">{$i18n.t('发送给')}</span>
				<select
					aria-label={$i18n.t('发送给')}
					class="w-full sm:w-auto {RW_FIELD} !py-2 !text-xs"
					bind:value={recipient}
				>
					<option value="all">
						{$i18n.t(comparisonMode === 'prompts' ? '同时发给 A/B' : '全部模型')} ({lanes.length})
					</option>
					{#each lanes as lane}
						<option value={lane.trial.id}>{laneTitle(lane)}</option>
					{/each}
				</select>
			</label>
		{/if}

		<div class="min-w-0 flex-1">
			<textarea
				aria-label={$i18n.t('扮演学生交流')}
				aria-describedby={hint ? 'trial-send-hint' : undefined}
				rows="2"
				bind:value={message}
				on:keydown={handleKeydown}
				placeholder={$i18n.t('输入学生可能会问的问题（Enter 发送，Shift+Enter 换行）…')}
				class="w-full resize-none leading-relaxed {RW_FIELD}"
			></textarea>
		</div>

		<button
			type="button"
			disabled={!canSend}
			on:click={() => dispatch('send')}
			class="shrink-0 {RW_BTN_PRIMARY}"
		>
			{$i18n.t(sampleChanged && !message.trim() ? '发送复看' : '发送')}
		</button>
	</div>
</div>
