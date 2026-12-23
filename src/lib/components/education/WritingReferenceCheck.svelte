<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import type { WritingNode } from '$lib/utils/writing-document';
	import {
		checkWritingReferences,
		writingCheckInput,
		type WritingCheckIssue
	} from '$lib/utils/writing-references';

	// 引用与图号检查是**纯提示辅助**：只报告问题，绝不拦截保存或提交。
	export let content: WritingNode | null = null;

	const i18n = getContext<Writable<I18nType>>('i18n');
	$: report = checkWritingReferences(
		content ? writingCheckInput(content) : { text: '', imageCount: 0 }
	);
	$: issues = report.issues;

	const join = (numbers: number[]) => numbers.join('、');
	const describe = (issue: WritingCheckIssue) => {
		const numbers = join(issue.numbers);
		switch (issue.kind) {
			case 'cited_but_missing':
				return $i18n.t('正文引用了［{{numbers}}］，但参考文献列表里没有这些条目。', { numbers });
			case 'listed_but_uncited':
				return $i18n.t('参考文献列表里的［{{numbers}}］，正文没有引用。', { numbers });
			case 'duplicate_entry':
				return $i18n.t('参考文献编号重复：{{numbers}}。', { numbers });
			case 'gap_entry':
				return $i18n.t('参考文献编号跳号，缺少：{{numbers}}。', { numbers });
			case 'out_of_order_entry':
				return $i18n.t('参考文献编号没有按升序排列。');
			case 'dangling_figure':
				return $i18n.t('正文提到图 {{numbers}}，但当前稿件里没有这些图（可能删过图）。', {
					numbers
				});
		}
	};
</script>

<details
	class="mb-4 rounded-xl border border-gray-200 bg-white/70 p-3 text-sm dark:border-gray-800 dark:bg-gray-850/50"
	data-testid="writing-reference-check"
>
	<summary class="cursor-pointer text-sm font-medium text-gray-800 dark:text-gray-100">
		{$i18n.t('引用与图号检查')}
		<span class="ml-2 text-xs font-normal text-gray-500 dark:text-gray-400">
			{issues.length ? $i18n.t('发现 {{count}} 处可核对的地方', { count: issues.length }) : ''}
		</span>
	</summary>
	<p class="mt-2 text-xs text-gray-500 dark:text-gray-400">
		{$i18n.t('仅作提示，不会阻止保存或提交。')}
	</p>
	{#if !report.hasReferenceHeading}
		<!-- 没有标题就没有核对引用：即使有图号问题也要独立提示，不能被问题列表吞掉。 -->
		<p
			class="mt-2 text-xs text-gray-600 dark:text-gray-300"
			data-testid="reference-check-no-heading"
		>
			{$i18n.t('未检测到文末参考文献标题，暂未核对。')}
		</p>
	{/if}
	{#if !issues.length}
		{#if report.hasReferenceHeading}
			<p class="mt-2 text-xs text-gray-600 dark:text-gray-300" data-testid="reference-check-ok">
				{$i18n.t('没有发现引用或图号问题。')}
			</p>
		{/if}
	{:else}
		<ul class="mt-2 list-disc space-y-1 pl-5 text-xs text-amber-800 dark:text-amber-200">
			{#each issues as issue (issue.kind)}
				<li data-testid={'reference-issue-' + issue.kind}>{describe(issue)}</li>
			{/each}
		</ul>
	{/if}
</details>
