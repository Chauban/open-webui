<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import { extractTrialSample } from '$lib/apis/education/teaching';
	import EduBadge from '../EduBadge.svelte';
	import { RW_BTN_PRIMARY, RW_BTN_SECONDARY, RW_PAPER_SHEET } from '../authoring-styles';
	import { explainTrialError, nonWhitespaceChars } from './trial-helpers';

	const i18n = getContext('i18n');
	const dispatch = createEventDispatcher<{
		start: void;
		restoreBaseline: void;
	}>();

	export let sample = '';
	export let baseline: string | null = null;
	export let draftMinChars = 0;
	export let started = false;
	export let busy = false;
	export let saving = false;
	export let hasSourceBranch = false;
	export let startLabel = '';

	let fileInput: HTMLInputElement;
	let importing = false;
	let importError = '';
	let importNotice = '';

	$: charCount = nonWhitespaceChars(sample);
	$: minRequired = Math.max(1, draftMinChars || 0);
	$: meetsMin = charCount >= minRequired;
	$: deltaFromBaseline = baseline !== null ? charCount - nonWhitespaceChars(baseline) : 0;
	$: modifiedFromBaseline = baseline !== null && sample !== baseline;
	$: canStart = !busy && !saving && !importing && (hasSourceBranch || meetsMin);

	async function handleFileChange(event: Event) {
		const target = event.currentTarget as HTMLInputElement;
		const file = target.files?.[0];
		target.value = '';
		if (!file) return;
		importing = true;
		importError = '';
		importNotice = '';
		try {
			const extracted = await extractTrialSample(file);
			sample = extracted.text;
			importNotice = $i18n.t('已导入「{{name}}」（{{chars}} 字）', {
				name: extracted.filename,
				chars: extracted.chars
			});
		} catch (error) {
			importError = explainTrialError(error);
		} finally {
			importing = false;
		}
	}
</script>

<div class="flex h-full min-h-0 flex-col bg-[#FAF8F4] dark:bg-gray-900/60">
	<!-- 样稿头部 -->
	<div
		class="flex flex-wrap items-center justify-between gap-2 border-b border-[#DCE2E9] bg-white px-4 py-2.5 dark:border-gray-800 dark:bg-gray-900"
	>
		<div class="flex flex-wrap items-center gap-2">
			<h3 class="text-sm font-semibold text-[#253448] dark:text-gray-100">
				{$i18n.t('模拟学生样稿')}
			</h3>
			<EduBadge tone={meetsMin ? 'gray' : 'amber'} soft>
				{charCount}
				{$i18n.t('字')}
				{#if draftMinChars > 0}
					/ {$i18n.t('至少 {{count}} 字', { count: draftMinChars })}
				{/if}
			</EduBadge>
			{#if started && modifiedFromBaseline}
				<EduBadge tone="sky" soft>
					{$i18n.t('已相对初稿修改')}
					{deltaFromBaseline === 0
						? ''
						: deltaFromBaseline > 0
							? ` +${deltaFromBaseline}`
							: ` ${deltaFromBaseline}`}
				</EduBadge>
			{/if}
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<input
				bind:this={fileInput}
				type="file"
				accept=".txt,.md,.docx,.doc,.pdf"
				class="hidden"
				on:change={handleFileChange}
			/>
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				disabled={importing || busy}
				on:click={() => fileInput?.click()}
			>
				{importing ? $i18n.t('正在提取…') : $i18n.t('导入文档')}
			</button>
			{#if started && modifiedFromBaseline}
				<button
					type="button"
					class={RW_BTN_SECONDARY}
					disabled={busy}
					on:click={() => dispatch('restoreBaseline')}
				>
					{$i18n.t('恢复本轮初稿')}
				</button>
			{/if}
		</div>
	</div>

	{#if importError}
		<div
			role="alert"
			class="border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
		>
			{importError}
		</div>
	{:else if importNotice}
		<div
			role="status"
			class="border-b border-emerald-200 bg-emerald-50/70 px-4 py-2 text-xs text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-300"
		>
			{importNotice}
		</div>
	{/if}

	<!-- 纸感编辑画布 -->
	<div class="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
		<div class="mx-auto flex h-full min-h-[280px] max-w-[46rem] flex-col {RW_PAPER_SHEET}">
			<textarea
				aria-label={$i18n.t('试教样稿')}
				bind:value={sample}
				disabled={busy}
				placeholder={$i18n.t(
					'在此粘贴一篇真实学生初稿，或点击右上角「导入文档」支持 Word / PDF / TXT。初读完成后，可直接在此修改正文来测试 AI 复看效果。'
				)}
				class="min-h-[260px] w-full flex-1 resize-none rounded-xl bg-transparent p-5 text-[15px] leading-[1.85] text-[#253448] outline-none placeholder:text-gray-400 disabled:opacity-60 dark:text-gray-100 dark:placeholder:text-gray-500"
			></textarea>
		</div>
	</div>

	<!-- 底部状态/启动栏 -->
	<div class="border-t border-[#DCE2E9] bg-white px-4 py-3 dark:border-gray-800 dark:bg-gray-900">
		{#if !meetsMin && !hasSourceBranch}
			<p class="mb-2 text-xs text-amber-700 dark:text-amber-400">
				{#if charCount === 0}
					{$i18n.t('请先粘贴或导入一篇学生样稿，再开始试教。')}
				{:else}
					{$i18n.t('当前样稿不足最低字数要求，还差 {{diff}} 字。', {
						diff: minRequired - charCount
					})}
				{/if}
			</p>
		{/if}

		{#if !started || hasSourceBranch}
			<button
				type="button"
				disabled={!canStart}
				on:click={() => dispatch('start')}
				class="w-full {RW_BTN_PRIMARY}"
			>
				{startLabel || $i18n.t(hasSourceBranch ? '从所选节点开始新测试' : '确认样稿并开始 AI 初读')}
			</button>
		{:else}
			<p class="text-xs text-[#647084] dark:text-gray-400">
				{$i18n.t('初读已完成。直接修改上方样稿后，在左侧点击发送即可模拟学生“改稿复看”。')}
			</p>
		{/if}
	</div>
</div>
