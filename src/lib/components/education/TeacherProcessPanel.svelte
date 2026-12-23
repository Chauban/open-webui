<script lang="ts">
	import { getContext, onMount, onDestroy } from 'svelte';
	import { get } from 'svelte/store';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import DOMPurify from 'dompurify';
	import { marked } from 'marked';
	import { getSubmissionProcess, type SubmissionProcess } from '$lib/apis/education';
	import type { TeacherConversationEvent } from '$lib/utils/teacher-writing-process';
	import {
		initialProcessState,
		processSnapshots,
		previousProcessSnapshot,
		snapshotLabel,
		conversationWithinRange,
		type ProcessViewState
	} from '$lib/utils/process-review';
	import { formatEpochTime, resolveErrorMessage } from '$lib/utils/education';
	import { THINKING_SETTING_TEXT } from '$lib/utils/ai-steps';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import { disclosureDuration } from '$lib/utils/disclosure';
	import {
		RW_BTN_SECONDARY,
		RW_FILTER_FIELD,
		RW_LINK,
		rwChoiceClass,
		rwSegmentTab
	} from './authoring-styles';
	const i18n = getContext<Writable<I18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);
	export let submissionId: string;
	export let finalVersionId: string;
	export let events: TeacherConversationEvent[] = [];
	export let editingEvents: any[] = [];
	export let state: ProcessViewState = initialProcessState();
	export let catalog: SubmissionProcess | null = null;
	export let onInspect: (request: {
		beforeId: string;
		afterId: string;
		mode: 'snapshot' | 'compare';
	}) => Promise<void> = async () => {};
	let loading = false;
	let error = '';
	let alive = true;
	let catalogRequest: Promise<SubmissionProcess | null> | null = null;
	$: snapshots = processSnapshots(catalog, state);
	$: hiddenCount = (catalog?.snapshots ?? []).filter((s) => !s.major).length;
	$: byId = new Map((catalog?.snapshots ?? []).map((s) => [s.id, s]));
	$: before = byId.get(state.range?.beforeId ?? '');
	$: after = byId.get(state.range?.afterId ?? '');
	$: rows = [
		...(state.filter === 'changes'
			? []
			: events
					.filter(
						(e) =>
							!state.range ||
							!before ||
							!after ||
							conversationWithinRange(e.created_at, before, after)
					)
					.map((event) => ({ key: event.key, time: event.created_at, event, snapshot: null }))),
		...(state.filter === 'conversation'
			? []
			: snapshots
					.filter((s) => s.kind !== 'reading')
					.map((snapshot) => ({
						key: `snapshot:${snapshot.id}`,
						time: snapshot.created_at ?? 0,
						event: null,
						snapshot
					})))
	].sort((a, b) => a.time - b.time);
	const html = (text: string) => DOMPurify.sanitize(marked.parse(text, { async: false }) as string);
	// Measure both layouts so a long reply expands smoothly from its three-line preview.
	function preview(node: HTMLElement, expanded: boolean) {
		let animation: Animation | undefined;
		node.classList.toggle('line-clamp-3', !expanded);
		return {
			update(next: boolean) {
				const height = node.getBoundingClientRect().height;
				animation?.cancel();
				node.classList.toggle('line-clamp-3', !next);
				if (node.animate && disclosureDuration()) {
					animation = node.animate(
						[
							{ height: `${height}px`, overflow: 'hidden' },
							{ height: `${node.getBoundingClientRect().height}px`, overflow: 'hidden' }
						],
						{ duration: disclosureDuration(), easing: 'ease' }
					);
				}
			},
			destroy() {
				animation?.cancel();
			}
		};
	}
	const ensureCatalog = async () => {
		if (catalog?.final_version_id === finalVersionId) return catalog;
		if (catalogRequest) return catalogRequest;
		loading = true;
		error = '';
		const id = submissionId,
			version = finalVersionId;
		catalogRequest = getSubmissionProcess(localStorage.token, id, version)
			.then((result) => {
				if (!alive || id !== submissionId || version !== finalVersionId) return null;
				catalog = result;
				state = {
					...state,
					beforeId: state.beforeId || result.default_before_id,
					afterId: state.afterId || result.default_after_id
				};
				return result;
			})
			.catch((err) => {
				if (alive) error = resolveErrorMessage(err, t);
				return null;
			})
			.finally(() => {
				if (alive) loading = false;
				catalogRequest = null;
			});
		return catalogRequest;
	};
	const inspect = (beforeId: string, afterId: string, mode: 'snapshot' | 'compare') =>
		onInspect({ beforeId, afterId, mode });
	const selectEvent = (event: TeacherConversationEvent) => {
		const id = catalog?.event_snapshots[event.key];
		if (!id) return;
		state = {
			...state,
			selectedKey: event.key,
			afterId: id,
			beforeId: previousProcessSnapshot(snapshots, id)
		};
		void inspect(id, id, 'snapshot');
	};
	const selectChange = (id: string) => {
		const prev = previousProcessSnapshot(snapshots, id);
		state = { ...state, selectedKey: `snapshot:${id}`, beforeId: prev, afterId: id };
		void inspect(prev, id, prev === id ? 'snapshot' : 'compare');
	};
	const compare = () => {
		if (state.beforeId && state.afterId) void inspect(state.beforeId, state.afterId, 'compare');
	};
	const setMode = (mode: 'process' | 'compare') => {
		state = { ...state, mode };
		if (mode === 'compare') compare();
	};
	export const showOverall = async () => {
		const value = await ensureCatalog();
		if (!value) return;
		state = {
			...state,
			mode: 'compare',
			beforeId: value.default_before_id,
			afterId: value.default_after_id,
			selectedKey: '',
			range: null
		};
		compare();
	};
	const step = (delta: number) => {
		const index = snapshots.findIndex((s) => s.id === state.afterId);
		const next = snapshots[index + delta];
		if (next) selectChange(next.id);
	};
	const toggle = (key: string) =>
		(state = {
			...state,
			expanded: state.expanded.includes(key)
				? state.expanded.filter((k) => k !== key)
				: [...state.expanded, key]
		});
	onMount(() => {
		void ensureCatalog();
	});
	onDestroy(() => {
		alive = false;
	});
</script>

<section aria-label={$i18n.t('写作过程浏览器')}>
	<div
		class="mb-3 inline-flex rounded-lg border border-[#DCE2E9] bg-[#F7F3EA]/75 p-0.5 dark:border-gray-700 dark:bg-gray-850"
	>
		<button
			type="button"
			class={rwSegmentTab(state.mode === 'process')}
			on:click={() => setMode('process')}>{$i18n.t('过程回放')}</button
		>
		<button
			type="button"
			class={rwSegmentTab(state.mode === 'compare')}
			disabled={!catalog}
			on:click={() => setMode('compare')}>{$i18n.t('版本对照')}</button
		>
	</div>
	<p class="mb-3 text-xs leading-5 text-[#647084] dark:text-gray-400">
		{$i18n.t(
			'点击记录，左侧查看对应稿件或修改。只展示本次提交保留的内容，不自动判断是否采纳建议。'
		)}
	</p>
	{#if loading}<p class="text-sm text-[#647084]" role="status">{$i18n.t('Loading...')}</p>{/if}
	{#if error}<p class="text-sm text-red-600" role="alert">{error}</p>
		<button type="button" class={RW_BTN_SECONDARY} on:click={ensureCatalog}
			>{$i18n.t('Retry')}</button
		>{/if}
	{#if catalog}
		{#if catalog.round_no > 1}<p class="mb-3 text-xs text-[#647084]">
				{$i18n.t('中间保存版本来自本轮；更早的详细过程请切换提交轮次查看。')}
			</p>{/if}
		{#if state.mode === 'compare'}
			<div class="grid gap-3 sm:grid-cols-2">
				<label class="text-xs font-medium text-[#4A596D] dark:text-gray-300"
					>{$i18n.t('起点稿件')}<select
						aria-label={$i18n.t('起点稿件')}
						class="mt-1 w-full {RW_FILTER_FIELD}"
						bind:value={state.beforeId}
						on:change={compare}
						>{#each snapshots as snapshot}<option value={snapshot.id}
								>{snapshotLabel(snapshot, t)}{snapshot.created_at
									? ` · ${formatEpochTime(snapshot.created_at)}`
									: ''}</option
							>{/each}</select
					></label
				>
				<label class="text-xs font-medium text-[#4A596D] dark:text-gray-300"
					>{$i18n.t('终点稿件')}<select
						aria-label={$i18n.t('终点稿件')}
						class="mt-1 w-full {RW_FILTER_FIELD}"
						bind:value={state.afterId}
						on:change={compare}
						>{#each snapshots as snapshot}<option value={snapshot.id}
								>{snapshotLabel(snapshot, t)}{snapshot.created_at
									? ` · ${formatEpochTime(snapshot.created_at)}`
									: ''}</option
							>{/each}</select
					></label
				>
			</div>
			<div class="my-3 flex flex-wrap gap-2">
				<button type="button" class={RW_BTN_SECONDARY} on:click={showOverall}
					>{$i18n.t('从起点到提交')}</button
				>
				<button
					type="button"
					class={RW_BTN_SECONDARY}
					disabled={snapshots.findIndex((s) => s.id === state.afterId) <= 0}
					on:click={() => step(-1)}>{$i18n.t('上一次修改')}</button
				>
				<button
					type="button"
					class={RW_BTN_SECONDARY}
					disabled={snapshots.findIndex((s) => s.id === state.afterId) >= snapshots.length - 1}
					on:click={() => step(1)}>{$i18n.t('下一次修改')}</button
				>
			</div>
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				on:click={() =>
					(state = {
						...state,
						mode: 'process',
						filter: 'conversation',
						range: { beforeId: state.beforeId, afterId: state.afterId }
					})}>{$i18n.t('看这期间的交流')}</button
			>
		{:else}
			<div class="mb-3 flex flex-wrap gap-1.5">
				{#each [{ key: 'all', label: '全部' }, { key: 'conversation', label: '只看对话' }, { key: 'changes', label: '只看修改' }] as filter}<button
						type="button"
						class={rwChoiceClass(state.filter === filter.key, true)}
						aria-pressed={state.filter === filter.key}
						on:click={() =>
							(state = {
								...state,
								filter: filter.key as ProcessViewState['filter'],
								range: filter.key === 'conversation' ? state.range : null
							})}>{$i18n.t(filter.label)}</button
					>{/each}
			</div>
			{#if state.range}<p class="mb-3 text-xs text-[#647084]">
					{$i18n.t('已按所选稿件的时间范围筛选交流。')}
					<button class={RW_LINK} type="button" on:click={() => (state = { ...state, range: null })}
						>{$i18n.t('查看全部过程')}</button
					>
				</p>{/if}
		{/if}
		{#if hiddenCount > 0}<label class="my-3 flex items-center gap-2 text-xs text-[#647084]"
				><input
					type="checkbox"
					class="accent-[#20406A] dark:accent-sky-400"
					bind:checked={state.showAutosaves}
				/>{$i18n.t('显示中间自动保存版本')}（{hiddenCount}）</label
			>{/if}
		{#if state.mode === 'process'}
			<div class="space-y-2.5" role="list">
				{#each rows as row (row.key)}
					<article
						role="listitem"
						class="rounded-lg border p-3 text-sm transition {state.selectedKey === row.key
							? 'border-[#20406A] bg-[#20406A]/5 dark:border-sky-400 dark:bg-sky-950/30'
							: 'border-[#E5EAF0] bg-[#FAFBFD] dark:border-gray-700 dark:bg-gray-850/60'}"
					>
						{#if row.event}
							{#if row.event.section_index}
								<p class="mb-2 flex items-center gap-2 text-xs text-[#647084] dark:text-gray-400">
									<span class="h-px flex-1 bg-[#DCE2E9] dark:bg-gray-700" aria-hidden="true"></span>
									<span
										>{$i18n.t(
											'学生在此开启了第 {{index}} 段新对话；之前的对话对 AI 不再可见，但完整保留。',
											{ index: row.event.section_index }
										)}</span
									>
									<span class="h-px flex-1 bg-[#DCE2E9] dark:bg-gray-700" aria-hidden="true"></span>
								</p>
							{/if}
							<div class="mb-2 flex items-center justify-between gap-2 text-xs text-[#647084]">
								<strong class="text-[#253448] dark:text-gray-200">{row.event.meta}</strong>
								<span>{formatEpochTime(row.time)}</span>
							</div>
							{#if row.event.role === 'assistant'}<p class="mb-2 text-xs text-[#647084]">
									<span class="break-words"
										>{$i18n.t('Model: {{model}}', {
											model: row.event.model_id ?? $i18n.t('Model not recorded')
										})}</span
									>
									<span aria-hidden="true"> · </span>
									{row.event.thinking_level
										? $i18n.t('Thinking: {{level}}', {
												level: $i18n.t(
													THINKING_SETTING_TEXT[row.event.thinking_level] ??
														row.event.thinking_level
												)
											})
										: $i18n.t('Thinking level not recorded')}
								</p>{/if}
							<div
								class="prose prose-sm max-w-none break-words dark:prose-invert"
								use:preview={row.event.label.length <= 180 || state.expanded.includes(row.key)}
							>
								{@html html(row.event.label)}
							</div>
							<div class="mt-2 flex flex-wrap gap-3 text-xs">
								{#if catalog.event_snapshots[row.key]}<button
										type="button"
										class="{RW_LINK} underline-offset-4"
										aria-label={`${$i18n.t('查看稿件：')}${row.event.meta}`}
										on:click={() => selectEvent(row.event!)}>{$i18n.t('查看对应稿件')}</button
									>{/if}
								{#if row.event.label.length > 180}<button
										type="button"
										class="text-[#647084] underline hover:text-[#20406A]"
										aria-expanded={state.expanded.includes(row.key)}
										on:click={() => toggle(row.key)}
										>{$i18n.t(state.expanded.includes(row.key) ? 'Collapse' : 'Expand full text')}
										<DisclosureChevron open={state.expanded.includes(row.key)} /></button
									>{/if}
							</div>
						{:else if row.snapshot}
							<button
								type="button"
								class="w-full text-left"
								data-testid={`process-snapshot-${row.snapshot.id}`}
								on:click={() => selectChange(row.snapshot!.id)}
							>
								<span class="font-medium text-[#253448] dark:text-gray-100"
									>{snapshotLabel(row.snapshot, t)}</span
								>
								<span class="ml-2 text-xs text-[#647084]"
									>{row.time ? formatEpochTime(row.time) : ''}</span
								>
								<span class="mt-1 block text-xs text-[#647084]"
									>{row.snapshot.used_by_ai
										? $i18n.t('曾提供给 AI 阅读')
										: $i18n.t('查看这一步的变化')}</span
								>
							</button>
						{/if}
					</article>
				{/each}
				{#if rows.length === 0}<p class="text-xs text-gray-500">
						{$i18n.t('该范围没有已记录的交流或修改。')}
					</p>{/if}
			</div>
			{#if state.filter !== 'conversation' && editingEvents.length > 0}<details
					class="mt-4 text-xs text-gray-500"
				>
					<summary class="cursor-pointer"
						>{$i18n.t('详细编辑记录')}（{editingEvents.length}）</summary
					>{#each editingEvents as event}<div
							class="mt-2 border-t border-gray-200 pt-2 dark:border-gray-700"
						>
							<p>{formatEpochTime(event.created_at)} · {event.meta} · {event.label}</p>
							{#if event.run?.inserted_text}<p class="whitespace-pre-wrap text-emerald-700">
									+ {event.run.inserted_text}
								</p>{/if}{#if event.run?.deleted_text}<p class="whitespace-pre-wrap text-rose-700">
									− {event.run.deleted_text}
								</p>{/if}
						</div>{/each}
				</details>{/if}
		{/if}
	{/if}
</section>
