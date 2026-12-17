<script lang="ts">
	// 教学模块的基础卡片面。此前 60 余处逐字重复 rounded-3xl border ... bg-white p-5，
	// 内距散落 p-4/p-5/p-6/p-8、悬停边框 gray-300/gray-400 各行其是。
	export let tone: 'default' | 'muted' | 'rose' | 'amber' | 'sky' = 'default';
	// none 用于内部自带内距的场景（表格容器）。
	export let padding: 'none' | 'md' | 'lg' = 'md';
	export let interactive = false;
	export let variant: 'default' | 'paper' = 'default';
	let className = '';
	export { className as class };

	const TONES = {
		default: 'border-gray-200 bg-white dark:border-gray-800 dark:bg-gray-850',
		muted: 'border-gray-200 bg-gray-50 dark:border-gray-800 dark:bg-gray-900',
		rose: 'border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/40',
		amber: 'border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/40',
		sky: 'border-sky-200 bg-sky-50 dark:border-sky-900 dark:bg-sky-950/40'
	};
	const PAPER_TONES = {
		default:
			'border-[#DCE2E9] bg-white shadow-[0_1px_2px_rgba(21,49,78,0.04)] dark:border-gray-800 dark:bg-gray-900',
		muted: 'border-[#E5EAF0] bg-[#FAFBFD] dark:border-gray-800 dark:bg-gray-850/60',
		rose: 'border-rose-200 bg-rose-50/85 dark:border-rose-900 dark:bg-rose-950/40',
		amber: 'border-amber-200 bg-amber-50/85 dark:border-amber-900 dark:bg-amber-950/40',
		sky: 'border-sky-200 bg-sky-50/85 dark:border-sky-900 dark:bg-sky-950/40'
	};
	const PADDINGS = { none: 'overflow-hidden', md: 'p-5', lg: 'p-6' };

	$: surface = `${variant === 'paper' ? 'rounded-xl' : 'rounded-3xl'} border ${
		variant === 'paper' ? PAPER_TONES[tone] : TONES[tone]
	} ${PADDINGS[padding]} ${className}`;
</script>

{#if interactive}
	<button
		type="button"
		class="{surface} w-full text-left transition hover:border-gray-400 dark:hover:border-gray-600"
		on:click
	>
		<slot />
	</button>
{:else}
	<div class={surface}>
		<slot />
	</div>
{/if}
