<script lang="ts">
	import { createEventDispatcher, getContext, onDestroy, onMount } from 'svelte';

	const i18n = getContext('i18n');
	const dispatch = createEventDispatcher<{ select: string }>();

	export let sections: Array<{ id: string; label: string; complete?: boolean }> = [];
	export let activeId = '';

	let observedActiveId = '';
	let observer: IntersectionObserver | null = null;

	$: resolvedActiveId = activeId || observedActiveId || sections[0]?.id || '';

	function setupObserver() {
		observer?.disconnect();
		if (typeof IntersectionObserver === 'undefined' || typeof document === 'undefined') return;
		const targets = sections
			.map((section) => document.getElementById(section.id))
			.filter((el): el is HTMLElement => Boolean(el));
		if (!targets.length) return;

		observer = new IntersectionObserver(
			(entries) => {
				const visible = entries
					.filter((entry) => entry.isIntersecting)
					.sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
				if (visible[0]?.target?.id) {
					observedActiveId = visible[0].target.id;
				}
			},
			{ rootMargin: '-12% 0px -65% 0px', threshold: 0 }
		);
		for (const target of targets) observer.observe(target);
	}

	onMount(() => {
		setupObserver();
	});

	$: if (typeof document !== 'undefined' && sections) {
		setupObserver();
	}

	onDestroy(() => {
		observer?.disconnect();
	});

	function handleSelect(event: MouseEvent, id: string) {
		event.preventDefault();
		observedActiveId = id;
		dispatch('select', id);
	}
</script>

<nav aria-label={$i18n.t('Sections')}>
	<ol class="space-y-0.5">
		{#each sections as section, index (section.id)}
			{@const isActive = resolvedActiveId === section.id}
			<li>
				<a
					href={`#${section.id}`}
					on:click={(event) => handleSelect(event, section.id)}
					class="flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs transition {isActive
						? 'bg-[#20406A]/8 font-medium text-[#20406A] dark:bg-sky-500/15 dark:text-sky-300'
						: 'text-[#647084] hover:bg-[#F5F7FA] hover:text-[#253448] dark:text-gray-400 dark:hover:bg-gray-800/70 dark:hover:text-gray-100'}"
				>
					<span class="flex min-w-0 items-center gap-2">
						<span class="tabular-nums opacity-65">{String(index + 1).padStart(2, '0')}</span>
						<span class="truncate">{$i18n.t(section.label)}</span>
					</span>
					{#if section.complete !== undefined}
						<span
							aria-hidden="true"
							class="h-1.5 w-1.5 shrink-0 rounded-full {section.complete
								? 'bg-emerald-500'
								: 'bg-gray-300 dark:bg-gray-700'}"
						></span>
					{/if}
				</a>
			</li>
		{/each}
	</ol>
</nav>
