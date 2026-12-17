<script context="module" lang="ts">
	export type TeacherStatItem = {
		label: string;
		value: string | number;
		hint?: string;
		tone?: 'default' | 'amber' | 'rose' | 'sky' | 'emerald';
		href?: string;
	};
</script>

<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { RW_PAPER_SHEET } from './authoring-styles';

	export let items: TeacherStatItem[] = [];
	let className = '';
	export { className as class };

	const i18n = getContext<Writable<i18nType>>('i18n');

	const LABEL_TONES: Record<NonNullable<TeacherStatItem['tone']>, string> = {
		default: 'text-[#647084] dark:text-gray-400',
		amber: 'text-amber-700 dark:text-amber-400',
		rose: 'text-rose-700 dark:text-rose-400',
		sky: 'text-sky-700 dark:text-sky-400',
		emerald: 'text-emerald-700 dark:text-emerald-400'
	};

	const VALUE_TONES: Record<NonNullable<TeacherStatItem['tone']>, string> = {
		default: 'text-[#15314E] dark:text-gray-100',
		amber: 'text-amber-700 dark:text-amber-300',
		rose: 'text-rose-700 dark:text-rose-300',
		sky: 'text-sky-700 dark:text-sky-300',
		emerald: 'text-emerald-700 dark:text-emerald-300'
	};

	$: gridCols =
		items.length >= 5
			? 'sm:grid-cols-2 lg:grid-cols-5'
			: items.length === 4
				? 'sm:grid-cols-2 lg:grid-cols-4'
				: items.length === 3
					? 'sm:grid-cols-3'
					: items.length === 2
						? 'sm:grid-cols-2'
						: 'grid-cols-1';
</script>

<div class="{RW_PAPER_SHEET} overflow-hidden {className}">
	<div
		class="grid divide-y divide-[#E5EAF0] sm:divide-x sm:divide-y-0 dark:divide-gray-800 {gridCols}"
	>
		{#each items as item}
			{@const tone = item.tone ?? 'default'}
			{#if item.href}
				<a
					href={item.href}
					class="group block px-4 py-3.5 transition hover:bg-[#FAF8F4]/75 dark:hover:bg-gray-800/40"
				>
					<div
						class="flex items-center justify-between gap-2 text-xs font-medium {LABEL_TONES[tone]}"
					>
						<span>{$i18n.t(item.label)}</span>
						<span
							aria-hidden="true"
							class="text-[#20406A] opacity-0 transition group-hover:opacity-100 dark:text-sky-300"
						>
							&rarr;
						</span>
					</div>
					<div
						class="mt-1.5 text-2xl font-semibold tabular-nums tracking-tight {VALUE_TONES[tone]}"
					>
						{item.value}
					</div>
					{#if item.hint}
						<div class="mt-1 text-xs text-[#647084] dark:text-gray-500">{$i18n.t(item.hint)}</div>
					{/if}
				</a>
			{:else}
				<div class="px-4 py-3.5">
					<div class="text-xs font-medium {LABEL_TONES[tone]}">{$i18n.t(item.label)}</div>
					<div
						class="mt-1.5 text-2xl font-semibold tabular-nums tracking-tight {VALUE_TONES[tone]}"
					>
						{item.value}
					</div>
					{#if item.hint}
						<div class="mt-1 text-xs text-[#647084] dark:text-gray-500">{$i18n.t(item.hint)}</div>
					{/if}
				</div>
			{/if}
		{/each}
	</div>

	{#if $$slots.footer}
		<div
			class="border-t border-[#E5EAF0] bg-[#FAFBFD] px-4 py-3 dark:border-gray-800 dark:bg-gray-850/60"
		>
			<slot name="footer" />
		</div>
	{/if}
</div>
