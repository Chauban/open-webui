<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import type { TrialModelOption } from '$lib/apis/education/teaching';
	import Markdown from '$lib/components/chat/Messages/Markdown.svelte';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import EduBadge from '../EduBadge.svelte';
	import { RW_BTN_PRIMARY_SM, RW_BTN_SECONDARY, RW_PAPER_SHEET } from '../authoring-styles';
	import { teachingTrialStatus } from '$lib/utils/teaching-trial-status';
	import { thinkingLabel, type TrialLane } from './trial-helpers';

	const i18n = getContext('i18n');
	const t = (key: string, options?: Record<string, unknown>) => $i18n.t(key, options);
	const dispatch = createEventDispatcher<{
		adopt: TrialLane;
		savePlan: TrialLane;
		stop: TrialLane;
		retry: TrialLane;
		fold: TrialLane;
		branch: { trialId: string; sequence: number };
	}>();

	export let lane: TrialLane;
	export let title = '';
	export let model: TrialModelOption | null | undefined = undefined;
	export let searchAvailable = false;
	export let isSavedPlan = false;
	export let published = false;
	export let globalBusy = false;
	export let foldable = false;
	export let embedded = false;

	let openMenuIndex: number | null = null;

	$: outcome = teachingTrialStatus(lane.trial);
	$: isRunning = lane.busy || Boolean(lane.trial.state.running_event_id);
	$: hasReadyOutput = lane.trial.events.some((e) => e.call?.status === 'ready');
	$: isReusedFirstRead = Boolean(lane.trial.events[0]?.call?.reused_from_trial_id);
	$: canRetryLatest =
		!lane.busy && (lane.trial.events.at(-1)?.call?.status === 'failed' || Boolean(lane.pending));

	$: statusTone = isRunning
		? ('sky' as const)
		: outcome.status === 'ready'
			? ('emerald' as const)
			: outcome.status === 'failed'
				? ('rose' as const)
				: ('gray' as const);

	function branchNodeForMessage(messageIndex: number) {
		return lane.trial.events.find(
			(event) => !event.state.running_event_id && event.state.dialogue.length === messageIndex + 1
		);
	}
</script>

<svelte:window
	on:click={() => {
		if (openMenuIndex !== null) openMenuIndex = null;
	}}
/>

<section
	aria-label={title}
	class="flex min-w-0 flex-col {embedded
		? 'h-full min-h-0 bg-white dark:bg-gray-950'
		: `overflow-hidden ${RW_PAPER_SHEET}`}"
>
	<!-- 泳道/对话头部 -->
	<header
		class="flex flex-wrap items-start justify-between gap-3 border-b border-[#DCE2E9] bg-white px-4 py-2.5 dark:border-gray-800 dark:bg-gray-900"
	>
		<div class="min-w-0 flex-1 space-y-0.5">
			<div class="flex flex-wrap items-center gap-2">
				<h3 class="truncate text-sm font-semibold text-[#253448] dark:text-gray-100">
					{title}
				</h3>
				<EduBadge tone={statusTone} soft>
					{$i18n.t(isRunning ? '正在生成…' : outcome.label)}
				</EduBadge>
				{#if isReusedFirstRead}
					<EduBadge tone="sky" soft>{$i18n.t('沿用初读')}</EduBadge>
				{/if}
			</div>
			<div class="flex flex-wrap items-center gap-2 text-xs text-[#647084] dark:text-gray-400">
				<span>
					{$i18n.t('深度思考')}：{thinkingLabel(lane.trial.config.ai.thinking, model, t)}
				</span>
				{#if searchAvailable || lane.trial.config.ai.web_search}
					<span>·</span>
					<span>
						{$i18n.t(lane.trial.config.ai.web_search ? '资料搜索开启' : '资料搜索关闭')}
					</span>
				{/if}
			</div>
		</div>

		<div class="flex shrink-0 flex-wrap items-center gap-2">
			{#if embedded}
				<button
					type="button"
					class={RW_BTN_SECONDARY}
					disabled={!hasReadyOutput || isSavedPlan}
					on:click={() => dispatch('savePlan', lane)}
				>
					{$i18n.t(isSavedPlan ? '已收藏方案' : '收藏方案')}
				</button>
				<button
					type="button"
					disabled={!hasReadyOutput || published || isRunning}
					on:click={() => dispatch('adopt', lane)}
					class={RW_BTN_PRIMARY_SM}
				>
					{$i18n.t('应用到本作业')}
				</button>
			{/if}

			{#if foldable}
				<button
					type="button"
					aria-label={`${$i18n.t('收起')} ${title}`}
					aria-expanded="true"
					on:click={() => dispatch('fold', lane)}
					class="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-gray-500 transition hover:bg-gray-100 hover:text-gray-800 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-200"
				>
					{$i18n.t('收起')}
					<DisclosureChevron open={true} />
				</button>
			{/if}
		</div>
	</header>

	<!-- 对话内容流 -->
	<div
		class="trial-dialogue-body min-h-0 flex-1 overflow-y-auto {embedded
			? ''
			: 'max-h-[62vh] min-h-[260px]'}"
	>
		{#each lane.trial.state.dialogue as entry, n}
			{@const isUser = entry.role === 'user'}
			{@const node = !isUser ? branchNodeForMessage(n) : undefined}
			<article
				class="px-4 py-4 sm:px-5 {n > 0
					? 'border-t border-gray-100 dark:border-gray-800'
					: ''} {isUser ? 'bg-[#F7F3EA]/55 dark:bg-gray-850/70' : 'bg-white dark:bg-gray-950/40'}"
			>
				<div class="mb-2 flex items-center justify-between gap-2">
					<span
						class="inline-flex items-center gap-1.5 text-xs font-medium {isUser
							? 'text-[#20406A] dark:text-sky-300'
							: 'text-[#647084] dark:text-gray-400'}"
					>
						<span
							class="h-1.5 w-1.5 rounded-full {isUser
								? 'bg-[#20406A] dark:bg-sky-400'
								: 'bg-[#FF6A45]'}"
						></span>
						{$i18n.t(isUser ? '模拟学生' : n === 0 ? 'AI 初读反馈' : 'AI 辅导回复')}
					</span>

					{#if node}
						<div class="relative">
							<button
								type="button"
								aria-label={$i18n.t('更多操作')}
								aria-expanded={openMenuIndex === n}
								disabled={globalBusy}
								on:click|stopPropagation={() => (openMenuIndex = openMenuIndex === n ? null : n)}
								class="rounded-lg px-2 py-0.5 text-xs text-gray-400 transition hover:bg-gray-100 hover:text-gray-700 disabled:opacity-40 dark:hover:bg-gray-800 dark:hover:text-gray-200"
							>
								⋯
							</button>
							{#if openMenuIndex === n}
								<div
									role="menu"
									class="absolute right-0 z-20 mt-1 w-48 rounded-lg border border-[#DCE2E9] bg-white p-1 shadow-lg dark:border-gray-700 dark:bg-gray-900"
								>
									<button
										type="button"
										role="menuitem"
										disabled={globalBusy}
										on:click|stopPropagation={() => {
											openMenuIndex = null;
											dispatch('branch', {
												trialId: lane.trial.id,
												sequence: node.sequence
											});
										}}
										class="w-full rounded-md px-3 py-1.5 text-left text-xs text-[#253448] transition hover:bg-[#F7F3EA] dark:text-gray-200 dark:hover:bg-gray-800"
									>
										{$i18n.t('从此处分叉测试新配置')}
									</button>
								</div>
							{/if}
						</div>
					{/if}
				</div>

				<div class="trial-markdown text-[14.5px] leading-[1.8] text-[#253448] dark:text-gray-100">
					<Markdown id={`${lane.trial.id}-${n}`} content={entry.content} />
				</div>
			</article>
		{/each}

		{#if lane.partial}
			<article
				class="border-t border-gray-100 bg-white px-4 py-4 sm:px-5 dark:border-gray-800 dark:bg-gray-950/40"
			>
				<div
					class="mb-2 flex items-center gap-1.5 text-xs font-medium text-[#647084] dark:text-gray-400"
				>
					<span class="h-1.5 w-1.5 animate-pulse rounded-full bg-[#FF6A45]"></span>
					{$i18n.t(lane.trial.state.dialogue.length === 0 ? 'AI 初读反馈' : 'AI 辅导回复')}
				</div>
				<div class="trial-markdown text-[14.5px] leading-[1.8] text-[#253448] dark:text-gray-100">
					<Markdown id={`${lane.trial.id}-stream`} content={lane.partial} done={false} />
				</div>
			</article>
		{/if}

		{#if isRunning}
			<div
				class="flex items-center justify-between gap-3 border-t border-gray-100 bg-sky-50/50 px-4 py-3 text-xs text-[#20406A] sm:px-5 dark:border-gray-800 dark:bg-sky-950/20 dark:text-sky-300"
			>
				<span role="status" class="flex items-center gap-2">
					<span class="inline-block h-2 w-2 animate-ping rounded-full bg-[#20406A] dark:bg-sky-400"
					></span>
					{$i18n.t(lane.partial ? '正在流式输出…' : 'AI 正在思考并阅读样稿…')}
				</span>
				<button type="button" class={RW_BTN_SECONDARY} on:click={() => dispatch('stop', lane)}>
					{$i18n.t('停止生成')}
				</button>
			</div>
		{:else if outcome.status === 'failed'}
			<div
				class="space-y-2 border-t border-red-100 bg-red-50/60 px-4 py-4 sm:px-5 dark:border-red-900/40 dark:bg-red-950/30"
			>
				<p role="alert" class="text-sm text-red-700 dark:text-red-300">
					{$i18n.t(outcome.message)}
				</p>
				{#if canRetryLatest}
					<button type="button" class={RW_BTN_SECONDARY} on:click={() => dispatch('retry', lane)}>
						{$i18n.t('重试本次生成')}
					</button>
				{/if}
			</div>
		{:else if outcome.status === 'stopped'}
			<div
				class="border-t border-gray-100 bg-gray-50/80 px-4 py-3 text-xs text-gray-600 sm:px-5 dark:border-gray-800 dark:bg-gray-900 dark:text-gray-400"
			>
				<p role="status">{$i18n.t(outcome.message)}</p>
			</div>
		{:else if outcome.status === 'idle' && !lane.trial.state.dialogue.length && !lane.error}
			<div class="flex flex-col items-center justify-center px-6 py-12 text-center">
				<div
					class="mb-3 flex h-9 w-9 items-center justify-center rounded-lg bg-[#F7F3EA] text-base text-[#20406A] dark:bg-gray-800 dark:text-sky-300"
				>
					✦
				</div>
				<p class="text-sm font-medium text-[#253448] dark:text-gray-200">
					{$i18n.t('准备就绪，等待样稿初读')}
				</p>
				<p class="mt-1 max-w-sm text-xs leading-relaxed text-[#647084] dark:text-gray-400">
					{$i18n.t(
						embedded
							? '在右侧粘贴或导入一篇学生初稿，点击「确认样稿并开始 AI 初读」即可查看真实辅导效果。'
							: '点击上方「开始并行测试」，查看该方案的初读反馈。'
					)}
				</p>
			</div>
		{/if}

		{#if lane.error && !lane.busy && !['failed', 'stopped'].includes(outcome.status)}
			<div
				class="space-y-2 border-t border-red-100 bg-red-50/60 px-4 py-3 sm:px-5 dark:border-red-900/40 dark:bg-red-950/30"
			>
				<p role="alert" class="text-xs text-red-700 dark:text-red-300">{$i18n.t(lane.error)}</p>
				{#if canRetryLatest}
					<button type="button" class={RW_BTN_SECONDARY} on:click={() => dispatch('retry', lane)}>
						{$i18n.t('重试')}
					</button>
				{/if}
			</div>
		{/if}
	</div>

	<!-- 对比泳道底部操作栏 -->
	{#if !embedded}
		<footer
			class="flex flex-wrap items-center justify-between gap-2 border-t border-[#DCE2E9] bg-[#FAF8F4] px-4 py-2.5 dark:border-gray-800 dark:bg-gray-900/80"
		>
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				disabled={!hasReadyOutput || isSavedPlan}
				on:click={() => dispatch('savePlan', lane)}
			>
				{$i18n.t(isSavedPlan ? '已收藏' : '收藏方案')}
			</button>
			<button
				type="button"
				disabled={!hasReadyOutput || published || isRunning}
				on:click={() => dispatch('adopt', lane)}
				class={RW_BTN_PRIMARY_SM}
			>
				{$i18n.t('应用到本作业')}
			</button>
		</footer>
	{/if}
</section>

<style>
	.trial-markdown {
		overflow-wrap: anywhere;
	}
	.trial-markdown :global(table) {
		display: block;
		max-width: 100%;
		overflow-x: auto;
	}
	.trial-markdown :global(th),
	.trial-markdown :global(td) {
		padding: 8px 12px;
		vertical-align: top;
	}
</style>
