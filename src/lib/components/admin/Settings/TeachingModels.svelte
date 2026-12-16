<script lang="ts">
	import { getContext, onMount } from 'svelte';
	import { teachingApi } from '$lib/apis/education/teaching';
	const i18n = getContext('i18n');
	type TeachingModelOption = { id: string; name: string };
	let publicModels: TeachingModelOption[] = [];
	let savedIds: string[] = [];
	let selected: string[] = [];
	let recommended = '';
	let error = '';
	let status = '';
	let busy = false;
	type PublishedAssignment = {
		id: string;
		title: string;
		classroom: string | null;
		model_id: string;
	};
	type Settings = {
		options: TeachingModelOption[];
		policy: { model_ids: string[]; recommended_model_id: string | null };
		assignments: PublishedAssignment[];
		snapshot: string;
	};
	let snapshot = '';
	let assignments: PublishedAssignment[] = [];
	let replacements: Record<string, string> = {};
	let needsReload = false;
	$: unavailableIds = savedIds.filter((id) => !publicModels.some((model) => model.id === id));
	$: selectedPublicModels = publicModels.filter((model) => selected.includes(model.id));
	$: visibleRecommended = selectedPublicModels.some((model) => model.id === recommended)
		? recommended
		: '';
	$: sources = [...new Set(assignments.map((item) => item.model_id))];
	$: selectedIds = selectedPublicModels.map((model) => model.id);
	$: incomplete = sources.filter((source) =>
		replacements[source]
			? !selectedIds.includes(replacements[source]) || !!replacements[replacements[source]]
			: !selectedIds.includes(source)
	);
	function modelName(id: string) {
		return publicModels.find((model) => model.id === id)?.name ?? id;
	}
	function clearFeedback() {
		status = '';
		if (!needsReload) error = '';
	}
	function accept(result: Settings) {
		publicModels = result.options;
		savedIds = result.policy.model_ids;
		selected = [...savedIds];
		recommended = result.policy.recommended_model_id ?? '';
		assignments = result.assignments;
		snapshot = result.snapshot;
		replacements = {};
		needsReload = false;
	}
	async function load() {
		busy = true;
		error = '';
		try {
			accept(await teachingApi<Settings>('/admin/teaching-models'));
		} catch (e) {
			error = String(e.detail ?? e.message ?? e);
			needsReload = true;
		} finally {
			busy = false;
		}
	}
	onMount(() => {
		void load();
	});
	async function save() {
		if (busy || !snapshot || needsReload || incomplete.length) return;
		busy = true;
		status = 'Saving...';
		error = '';
		try {
			accept(
				await teachingApi<Settings>('/admin/teaching-models', 'PUT', {
					model_ids: selectedIds,
					recommended_model_id: visibleRecommended || null,
					expected_snapshot: snapshot,
					replacements: Object.fromEntries(
						Object.entries(replacements).filter(([, target]) => target)
					)
				})
			);
			status = '已保存';
		} catch (e) {
			status = '';
			needsReload = e.status === 409;
			error = $i18n.t(String(e.detail ?? e.message ?? e));
		} finally {
			busy = false;
		}
	}
</script>

<section
	class="my-4 space-y-3 rounded-xl border p-4 dark:border-gray-700"
	on:change={clearFeedback}
>
	<h2 class="font-semibold">{$i18n.t('初稿修订教学模型')}</h2>
	<p class="text-sm">
		{$i18n.t(
			'取消在用模型的授权前，请为下列作业选择替代模型。保存后，学生的下一次初读或交流使用新模型。'
		)}
	</p>
	<p class="text-sm text-gray-500">
		{$i18n.t('Only public models from Model Settings are listed here.')}
	</p>
	<p class="text-sm text-gray-500">
		{$i18n.t(
			'The recommended model is preselected when preparing an assignment. Published assignments use their saved coaching model. Image-to-text uses the separate platform setting.'
		)}
	</p>
	{#each publicModels as model}<label class="flex gap-2"
			><input
				type="checkbox"
				disabled={busy}
				bind:group={selected}
				value={model.id}
			/>{model.name}</label
		>{:else}<p class="text-sm text-gray-500">
			{$i18n.t('No public models available. Make a model public in Model Settings first.')}
		</p>{/each}
	{#if unavailableIds.length}
		<p class="text-sm">
			{$i18n.t(
				'Previously authorized models unavailable for teaching. Saving removes their authorization.'
			)}
		</p>
		<ul class="list-disc pl-5">
			{#each unavailableIds as id}<li>{id}</li>{/each}
		</ul>
	{/if}
	<label
		>{$i18n.t('推荐模型')}<select
			class="mx-2 rounded-lg dark:bg-gray-800"
			value={visibleRecommended}
			disabled={busy}
			on:change={(event) => {
				recommended = event.currentTarget.value;
			}}
			><option value="">{$i18n.t('不指定')}</option>{#each selectedPublicModels as model}<option
					value={model.id}>{model.name}</option
				>{/each}</select
		></label
	>
	{#each sources as source}
		<details class="my-3 rounded-lg border p-3" open={!selectedIds.includes(source)}>
			<summary
				>{modelName(source)} · {$i18n.t('已布置作业')} ({assignments.filter(
					(item) => item.model_id === source
				).length})
				{#if incomplete.includes(source)}
					<span class="text-sm text-amber-800 dark:text-amber-300">{$i18n.t('请选择替代模型')}</span
					>
				{/if}
			</summary>
			<ul class="my-2 text-sm">
				{#each assignments.filter((item) => item.model_id === source) as item}
					<li>{item.classroom ?? ''} · {item.title}</li>
				{/each}
			</ul>
			<label
				>{$i18n.t('替换这些作业的模型')}
				<select disabled={busy} bind:value={replacements[source]} class="mx-2 rounded border">
					<option value=""
						>{selectedIds.includes(source)
							? $i18n.t('保留当前模型')
							: $i18n.t('请选择替代模型')}</option
					>
					{#each selectedPublicModels.filter((model) => model.id !== source) as model}
						<option value={model.id}>{model.name}</option>
					{/each}
				</select>
			</label>
		</details>
	{/each}
	{#if needsReload}<button type="button" on:click={load}>{$i18n.t('重新加载')}</button>{/if}
	{#if incomplete.length}
		<p role="alert" class="break-words text-sm text-amber-800 dark:text-amber-300">
			{#if !selectedIds.length}
				{$i18n.t('已有作业在使用教学模型，请先勾选至少一个模型。')}
			{:else}
				{$i18n.t('暂时无法保存。请展开以下作业组，选择已勾选且不会被替换的模型。')}
			{/if}
			{incomplete.map(modelName).join(', ')}
		</p>
	{/if}
	{#if error}
		<p role="alert" class="break-words text-sm text-red-700 dark:text-red-300">{error}</p>
	{/if}
	<button
		type="button"
		class="rounded-lg border px-3 py-2 disabled:cursor-not-allowed disabled:opacity-50"
		disabled={busy || !snapshot || needsReload || incomplete.length > 0}
		on:click={save}>{$i18n.t('保存教学模型')}</button
	>
	<p role="status">{status ? $i18n.t(status) : ''}</p>
</section>
