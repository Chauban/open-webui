<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import {
		createDiscussionLedgerItem,
		deleteDiscussionLedgerItem,
		updateDiscussionLedgerItem,
		type DiscussionLedgerItem,
		type DiscussionLedgerStatus
	} from '$lib/apis/education';

	const i18n = getContext<Writable<I18nType>>('i18n');

	export let sessionId = '';
	export let items: DiscussionLedgerItem[] = [];
	export let readonly = false;
	export let onChange: (items: DiscussionLedgerItem[]) => void = () => {};
	export let onLocate: (summary: string) => void = () => {};

	const STATUSES: Array<{ value: DiscussionLedgerStatus; label: string }> = [
		{ value: 'open', label: '待处理' },
		{ value: 'resolved', label: '已修改' },
		{ value: 'dismissed', label: '暂不采纳' }
	];

	let draft = '';
	let busy = false;
	let problem = '';

	$: handled = items.filter((item) => item.status !== 'open').length;

	const run = async (action: () => Promise<{ discussion_ledger: DiscussionLedgerItem[] }>) => {
		busy = true;
		problem = '';
		try {
			const result = await action();
			onChange(result.discussion_ledger ?? []);
		} catch (error) {
			problem = $i18n.t('台账保存失败，请重试。');
			console.error(error);
		} finally {
			busy = false;
		}
	};

	const add = () => {
		const summary = draft.trim();
		if (!summary) return;
		// 只有请求成功才清空输入：保存失败时学生写好的要点必须留在输入框里。
		void run(async () => {
			const result = await createDiscussionLedgerItem(localStorage.token, sessionId, {
				summary,
				source: 'manual'
			});
			draft = '';
			return result;
		});
	};

	const setStatus = (item: DiscussionLedgerItem, status: DiscussionLedgerStatus) =>
		void run(() => updateDiscussionLedgerItem(localStorage.token, sessionId, item.id, { status }));

	const remove = (item: DiscussionLedgerItem) =>
		void run(() => deleteDiscussionLedgerItem(localStorage.token, sessionId, item.id));
</script>

<section
	class="mb-4 rounded-lg border border-gray-200 p-3 text-sm dark:border-gray-700"
	aria-label={$i18n.t('本轮已讨论问题台账')}
>
	<div class="flex flex-wrap items-center justify-between gap-2">
		<span class="font-medium text-gray-700 dark:text-gray-200">{$i18n.t('本轮已讨论问题台账')}</span
		>
		<span class="text-xs text-gray-500" data-testid="discussion-ledger-progress">
			{$i18n.t('已处理 {{handled}}/{{total}}', { handled, total: items.length })}
		</span>
	</div>
	{#if !items.length}
		<p class="mt-2 text-xs text-gray-500">
			{$i18n.t('还没有记录。把 AI 提到的原句或自己的修改要点记进来。')}
		</p>
	{/if}
	<ul class="mt-2 space-y-2">
		{#each items as item (item.id)}
			<li class="rounded border border-gray-100 p-2 dark:border-gray-800">
				<p class="text-gray-700 dark:text-gray-200">{item.summary}</p>
				{#if item.note}<p class="mt-1 text-xs text-gray-500">{item.note}</p>{/if}
				<div class="mt-1 flex flex-wrap items-center gap-2 text-xs">
					{#each STATUSES as status (status.value)}
						<button
							type="button"
							class="rounded px-2 py-1 {item.status === status.value
								? 'bg-stone-200 text-gray-900 dark:bg-gray-700 dark:text-gray-100'
								: 'text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800'}"
							disabled={readonly || busy}
							aria-pressed={item.status === status.value}
							on:click={() => setStatus(item, status.value)}>{$i18n.t(status.label)}</button
						>
					{/each}
					<button
						type="button"
						class="text-sky-700 underline dark:text-sky-300"
						on:click={() => onLocate(item.summary)}>{$i18n.t('定位原文')}</button
					>
					{#if !readonly}
						<button
							type="button"
							class="text-gray-500 underline"
							disabled={busy}
							on:click={() => remove(item)}>{$i18n.t('Delete')}</button
						>
					{/if}
				</div>
			</li>
		{/each}
	</ul>
	{#if !readonly}
		<div class="mt-2 flex flex-wrap gap-2">
			<input
				class="min-w-48 flex-1 rounded border bg-transparent px-2 py-1 text-sm"
				maxlength="300"
				bind:value={draft}
				aria-label={$i18n.t('添加一条要点')}
				placeholder={$i18n.t('添加一条要点')}
			/>
			<button
				type="button"
				class="rounded px-2 py-1 text-xs text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800"
				disabled={busy || !draft.trim()}
				on:click={add}>{$i18n.t('加入台账')}</button
			>
		</div>
	{/if}
	{#if problem}
		<p role="status" class="mt-2 text-xs text-amber-700 dark:text-amber-300">{problem}</p>
	{/if}
</section>
