<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import type { ConversationSection } from '$lib/apis/education/types';

	const i18n = getContext('i18n');
	const dispatch = createEventDispatcher<{ open: void }>();

	export let sections: ConversationSection[] = [];
	export let busy = false;
	export let disabled = false;

	let expanded = false;

	// 只展示学生能看懂的段落序号与开启时间；服务端内部消息 id 不出现在界面上。
	const openedAt = (seconds: number) => new Date((seconds || 0) * 1000).toLocaleString();
</script>

<!--
	单对话内分节：历史消息一条不删，上方原对话完整保留为只读记录；这里只列出各分段的开启时间，
	并说明开启新段落后只有本段落之后的新消息会发给 AI。
-->
{#if sections.length}
	<div class="border-y border-gray-200 px-4 py-2 text-xs dark:border-gray-800">
		<div class="flex flex-wrap items-center justify-between gap-2">
			<div class="flex items-center gap-2 text-gray-600 dark:text-gray-300">
				<span class="h-px w-6 bg-gray-300 dark:bg-gray-700" aria-hidden="true"></span>
				<span
					>{$i18n.t(
						'上方原对话完整保留全部历史只读记录；开启新段落后，只有本段落之后的新消息会发给 AI。'
					)}</span
				>
			</div>
			<button
				type="button"
				class="underline"
				aria-expanded={expanded}
				on:click={() => (expanded = !expanded)}
			>
				{$i18n.t(expanded ? '收起分段记录' : '查看分段记录')}（{sections.length}）
			</button>
		</div>
		{#if expanded}
			<ul class="mt-2 space-y-1 text-gray-500 dark:text-gray-400">
				{#each sections as section (section.id)}
					<li>
						{$i18n.t('第 {{index}} 段（已保留为只读历史记录）· {{time}}', {
							index: section.index,
							time: openedAt(section.created_at)
						})}
					</li>
				{/each}
			</ul>
		{/if}
	</div>
{/if}

<div class="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs">
	<span class="text-gray-500 dark:text-gray-400">
		{$i18n.t('想换一个话题重新开始？开启新段落后，之前的对话保留为只读记录，AI 只看新段落。')}
	</span>
	<button type="button" class="underline" {disabled} on:click={() => dispatch('open')}>
		{$i18n.t(busy ? '正在开启…' : '开启新对话段落')}
	</button>
</div>
