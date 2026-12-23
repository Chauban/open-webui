<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import type { AiCandidate, TrialModelOption, WorkbenchInput } from '$lib/apis/education/teaching';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import EduBadge from '../EduBadge.svelte';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_FIELD,
		RW_FIELD_SM,
		RW_LABEL,
		RW_PAPER_SHEET,
		rwChoiceClass
	} from '../authoring-styles';
	import {
		allowedThinkingLevels,
		nonWhitespaceChars,
		thinkingLabel,
		type TrialMode
	} from './trial-helpers';

	const i18n = getContext('i18n');
	const t = (key: string, options?: Record<string, unknown>) => $i18n.t(key, options);
	const dispatch = createEventDispatcher<{
		change: void;
		run: void;
		saveOnly: void;
		close: void;
	}>();

	export let input: WorkbenchInput;
	export let mode: TrialMode = 'single';
	export let models: TrialModelOption[] = [];
	export let searchAvailable = false;
	export let busy = false;
	export let saving = false;
	export let unsaved = false;
	export let saved = false;
	export let isExistingAssignment = false;
	export let showActionFooter = true;
	export let showCollapse = false;
	export let runLabel = '';
	export let reuseNotice = '';

	let taskContextOpen = !input.title?.trim() && !input.description?.trim();

	const findModel = (id: string) => models.find((m) => m.id === id);
	const modelName = (id: string) => findModel(id)?.name ?? id;
	$: firstCandidate = input.candidates[0];
	$: firstModel = findModel(firstCandidate?.model_id ?? '');
	// 追问对话默认沿用主模型与主档位；选了别的模型才按那个模型的能力给档位。
	$: followUpModel = findModel(firstCandidate?.follow_up_model_id ?? '');
	$: followUpThinkingModel = followUpModel ?? firstModel;

	function notify() {
		input = { ...input };
		dispatch('change');
	}

	function updateSharedPrompt(value: string) {
		input = {
			...input,
			candidates: input.candidates.map((c) => ({ ...c, prompt: value }))
		};
		dispatch('change');
	}

	function updateSharedSettings(patch: Partial<AiCandidate>) {
		input = {
			...input,
			candidates: input.candidates.map((c) => ({ ...c, ...patch }))
		};
		dispatch('change');
	}

	function selectSingleModel(modelId: string) {
		const target = findModel(modelId);
		const allowed = allowedThinkingLevels(target);
		const nextThinking = allowed.includes(input.candidates[0]?.thinking)
			? input.candidates[0].thinking
			: 'model_default';
		input = {
			...input,
			candidates: [{ ...input.candidates[0], model_id: modelId, thinking: nextThinking }]
		};
		dispatch('change');
	}

	function toggleCompareModel(model: TrialModelOption) {
		const exists = input.candidates.find((c) => c.model_id === model.id);
		if (exists) {
			if (input.candidates.length > 1) {
				input = {
					...input,
					candidates: input.candidates.filter((c) => c.model_id !== model.id)
				};
				dispatch('change');
			}
			return;
		}
		if (input.candidates.length >= 3) return;
		input = {
			...input,
			candidates: [
				...input.candidates,
				{
					...input.candidates[0],
					model_id: model.id,
					thinking: 'model_default'
				}
			]
		};
		dispatch('change');
	}

	function updateFollowUp(patch: Partial<AiCandidate>) {
		input = {
			...input,
			candidates: input.candidates.map((c) => ({ ...c, ...patch }))
		};
		dispatch('change');
	}

	function copyPromptAtoB() {
		if (input.candidates.length < 2) return;
		input.candidates[1] = { ...input.candidates[1], prompt: input.candidates[0].prompt };
		notify();
	}
</script>

<div class="flex min-h-0 flex-1 flex-col">
	<div class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 sm:px-6">
		<div class="mx-auto max-w-screen-2xl space-y-4">
			<!-- Zone 1: 可折叠作业语境条 -->
			<section class={RW_PAPER_SHEET}>
				<div class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
					<div class="flex min-w-0 flex-1 items-center gap-2.5 text-xs">
						<span
							class="shrink-0 rounded-md bg-[#F7F3EA] px-2 py-0.5 font-medium text-[#20406A] dark:bg-gray-800 dark:text-sky-300"
						>
							{$i18n.t('作业语境')}
						</span>
						<span class="max-w-xs truncate font-semibold text-[#253448] dark:text-gray-100">
							{input.title.trim() || $i18n.t('未命名作业')}
						</span>
						<span class="hidden text-gray-300 sm:inline dark:text-gray-700">|</span>
						<span
							class="hidden min-w-0 flex-1 truncate text-[#647084] sm:inline dark:text-gray-400"
						>
							{input.description.trim() || $i18n.t('未填写作业要求')}
						</span>
						{#if isExistingAssignment}
							<EduBadge tone="amber" soft>{$i18n.t('仅本次试教预览')}</EduBadge>
						{/if}
					</div>

					<button
						type="button"
						aria-expanded={taskContextOpen}
						aria-label={$i18n.t(taskContextOpen ? '收起题目与要求' : '修改题目与要求')}
						on:click={() => (taskContextOpen = !taskContextOpen)}
						class="inline-flex shrink-0 items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-[#20406A] transition hover:bg-[#F7F3EA]/80 dark:text-sky-300 dark:hover:bg-gray-800"
					>
						<span>{$i18n.t(taskContextOpen ? '收起' : '修改题目与要求')}</span>
						<DisclosureChevron open={taskContextOpen} />
					</button>
				</div>

				{#if taskContextOpen}
					<div class="space-y-3 border-t border-[#ECEFF3] p-4 dark:border-gray-800">
						{#if isExistingAssignment}
							<p class="text-[11px] text-amber-700 dark:text-amber-400">
								{$i18n.t('已有作业仅应用 AI 配置，题目要求请在作业设置修改')}
							</p>
						{/if}
						<label class="block space-y-1">
							<span class={RW_LABEL}>{$i18n.t('作业题目')}</span>
							<input
								class="w-full {RW_FIELD}"
								bind:value={input.title}
								disabled={busy}
								on:input={notify}
							/>
						</label>
						<label class="block space-y-1">
							<span class={RW_LABEL}>{$i18n.t('作业要求')}</span>
							<textarea
								rows="3"
								class="w-full leading-relaxed {RW_FIELD}"
								bind:value={input.description}
								disabled={busy}
								on:input={notify}
							></textarea>
						</label>
					</div>
				{/if}
			</section>

			<!-- Zone 2 & 3: 按模式划分的清晰工作区 -->
			{#if mode === 'prompts'}
				<!-- 提示词 A/B：顶部共用参数条 + 左右等宽双栏卡片 -->
				<div class="{RW_PAPER_SHEET} flex flex-wrap items-end gap-4 px-4 py-3">
					<label class="min-w-[200px] flex-1 space-y-1">
						<span class={RW_LABEL}>{$i18n.t('共用模型')}</span>
						<select
							class="w-full {RW_FIELD}"
							value={input.candidates[0]?.model_id ?? ''}
							disabled={busy}
							on:change={(e) =>
								updateSharedSettings({
									model_id: e.currentTarget.value,
									thinking: 'model_default'
								})}
						>
							{#each models as model}
								<option value={model.id}>{model.name}</option>
							{/each}
						</select>
					</label>

					<label class="min-w-[160px] space-y-1">
						<span class={RW_LABEL}>{$i18n.t('深度思考')}</span>
						<select
							class="w-full {RW_FIELD}"
							value={firstCandidate?.thinking ?? 'model_default'}
							disabled={busy || !firstModel?.capabilities?.reasoning}
							on:change={(e) =>
								updateSharedSettings({
									thinking: e.currentTarget.value as AiCandidate['thinking']
								})}
						>
							{#each allowedThinkingLevels(firstModel) as level}
								<option value={level}>{thinkingLabel(level, firstModel, t)}</option>
							{/each}
						</select>
					</label>

					<label class="min-w-[200px] space-y-1">
						<span class={RW_LABEL}>{$i18n.t('追问对话模型')}</span>
						<select
							class="w-full {RW_FIELD}"
							value={firstCandidate?.follow_up_model_id ?? ''}
							disabled={busy}
							on:change={(e) => {
								const value = e.currentTarget.value;
								updateSharedSettings({
									follow_up_model_id: value || null,
									follow_up_thinking_level: value
										? (firstCandidate?.follow_up_thinking_level ?? null)
										: null
								});
							}}
						>
							<option value="">{$i18n.t('同辅导模型（默认）')}</option>
							{#each models as model}
								<option value={model.id}>{model.name}</option>
							{/each}
						</select>
					</label>

					<label class="min-w-[160px] space-y-1">
						<span class={RW_LABEL}>{$i18n.t('追问对话思考档位')}</span>
						<select
							class="w-full {RW_FIELD}"
							value={firstCandidate?.follow_up_thinking_level ?? ''}
							disabled={busy || !followUpThinkingModel?.capabilities?.reasoning}
							on:change={(e) => {
								const value = e.currentTarget.value;
								updateSharedSettings({
									follow_up_thinking_level: value ? (value as AiCandidate['thinking']) : null
								});
							}}
						>
							<option value="">{$i18n.t('同辅导模型档位（默认）')}</option>
							{#each allowedThinkingLevels(followUpThinkingModel) as level}
								<option value={level}>{thinkingLabel(level, followUpThinkingModel, t)}</option>
							{/each}
						</select>
					</label>

					{#if searchAvailable}
						<label
							class="flex cursor-pointer items-center gap-2 pb-2 text-xs font-medium text-[#253448] dark:text-gray-200"
						>
							<input
								type="checkbox"
								class="h-4 w-4 rounded accent-[#20406A]"
								checked={input.candidates[0]?.web_search === true}
								disabled={busy}
								on:change={(e) => updateSharedSettings({ web_search: e.currentTarget.checked })}
							/>
							{$i18n.t('允许按需搜索资料')}
						</label>
					{/if}
					<label
						class="flex cursor-pointer items-center gap-2 pb-2 text-xs font-medium text-[#253448] dark:text-gray-200"
					>
						<input
							type="checkbox"
							class="h-4 w-4 rounded accent-[#20406A]"
							checked={input.image_reading_enabled !== false}
							disabled={busy}
							on:change={(e) => {
								input.image_reading_enabled = e.currentTarget.checked;
								notify();
							}}
						/>
						{$i18n.t('允许 AI 读取样稿图片 / PDF')}
					</label>
				</div>

				<div class="grid gap-4 lg:grid-cols-2">
					{#each input.candidates as candidate, index}
						{@const letter = String.fromCharCode(65 + index)}
						<div class="{RW_PAPER_SHEET} space-y-2 p-4">
							<div class="flex items-center justify-between gap-2">
								<label
									for={`trial-prompt-${letter}`}
									class="text-sm font-semibold text-[#253448] dark:text-gray-100"
								>
									{$i18n.t('方案')}
									{letter} · {$i18n.t('辅导提示词')}
								</label>
								<div class="flex items-center gap-3 text-xs text-[#647084] dark:text-gray-400">
									<span class="tabular-nums">
										{nonWhitespaceChars(candidate.prompt)}
										{$i18n.t('字')}
									</span>
									{#if index === 1}
										<button
											type="button"
											class="font-medium text-[#20406A] hover:underline dark:text-sky-300"
											disabled={busy}
											on:click={copyPromptAtoB}
										>
											{$i18n.t('复制 A 到 B')}
										</button>
									{/if}
								</div>
							</div>
							<textarea
								id={`trial-prompt-${letter}`}
								class="min-h-[160px] w-full leading-relaxed sm:min-h-[210px] lg:min-h-[240px] {RW_FIELD}"
								bind:value={candidate.prompt}
								disabled={busy}
								on:input={notify}
							></textarea>
						</div>
					{/each}
				</div>
			{:else}
				<!-- 单方案 / 多模型对比：左提示词卡片 + 右模型参数卡片 -->
				<div class="grid items-start gap-4 lg:grid-cols-12">
					<div class="{RW_PAPER_SHEET} space-y-2 p-4 lg:col-span-7">
						<div class="flex items-center justify-between gap-2">
							<label
								for="trial-shared-prompt"
								class="text-sm font-semibold text-[#253448] dark:text-gray-100"
							>
								{$i18n.t('辅导提示词')}
							</label>
							<span class="text-xs tabular-nums text-[#647084] dark:text-gray-400">
								{nonWhitespaceChars(input.candidates[0]?.prompt ?? '')}
								{$i18n.t('字')}
							</span>
						</div>
						<textarea
							id="trial-shared-prompt"
							class="min-h-[160px] w-full leading-relaxed sm:min-h-[210px] lg:min-h-[250px] {RW_FIELD}"
							value={input.candidates[0]?.prompt ?? ''}
							disabled={busy}
							on:input={(e) => updateSharedPrompt(e.currentTarget.value)}
						></textarea>
					</div>

					<div class="{RW_PAPER_SHEET} space-y-3.5 p-4 lg:col-span-5">
						{#if mode === 'single'}
							<div class="text-sm font-semibold text-[#253448] dark:text-gray-100">
								{$i18n.t('模型与运行参数')}
							</div>
							<label class="block space-y-1">
								<span class={RW_LABEL}>{$i18n.t('辅导模型')}</span>
								<select
									class="w-full {RW_FIELD}"
									value={firstCandidate?.model_id ?? ''}
									disabled={busy}
									on:change={(e) => selectSingleModel(e.currentTarget.value)}
								>
									{#each models as model}
										<option value={model.id}>{model.name}</option>
									{/each}
								</select>
							</label>

							<label class="block space-y-1">
								<span class={RW_LABEL}>{$i18n.t('深度思考')}</span>
								<select
									class="w-full {RW_FIELD}"
									value={firstCandidate?.thinking ?? 'model_default'}
									disabled={busy || !firstModel?.capabilities?.reasoning}
									on:change={(e) => {
										input.candidates[0].thinking = e.currentTarget.value as AiCandidate['thinking'];
										notify();
									}}
								>
									{#each allowedThinkingLevels(firstModel) as level}
										<option value={level}>{thinkingLabel(level, firstModel, t)}</option>
									{/each}
								</select>
							</label>

							<label class="block space-y-1">
								<span class={RW_LABEL}>{$i18n.t('追问对话模型')}</span>
								<select
									class="w-full {RW_FIELD}"
									value={firstCandidate?.follow_up_model_id ?? ''}
									disabled={busy}
									on:change={(e) => {
										const value = e.currentTarget.value;
										updateFollowUp({
											follow_up_model_id: value || null,
											follow_up_thinking_level: value
												? (firstCandidate?.follow_up_thinking_level ?? null)
												: null
										});
									}}
								>
									<option value="">{$i18n.t('同辅导模型（默认）')}</option>
									{#each models as model}
										<option value={model.id}>{model.name}</option>
									{/each}
								</select>
							</label>

							<label class="block space-y-1">
								<span class={RW_LABEL}>{$i18n.t('追问对话思考档位')}</span>
								<select
									class="w-full {RW_FIELD}"
									value={firstCandidate?.follow_up_thinking_level ?? ''}
									disabled={busy || !followUpThinkingModel?.capabilities?.reasoning}
									on:change={(e) => {
										const value = e.currentTarget.value;
										updateFollowUp({
											follow_up_thinking_level: value ? (value as AiCandidate['thinking']) : null
										});
									}}
								>
									<option value="">{$i18n.t('同辅导模型档位（默认）')}</option>
									{#each allowedThinkingLevels(followUpThinkingModel) as level}
										<option value={level}>
											{thinkingLabel(level, followUpThinkingModel, t)}
										</option>
									{/each}
								</select>
							</label>

							{#if searchAvailable && firstCandidate}
								<label
									class="flex cursor-pointer items-center gap-2 border-t border-[#ECEFF3] pt-3 text-xs font-medium text-[#253448] dark:border-gray-800 dark:text-gray-200"
								>
									<input
										type="checkbox"
										class="h-4 w-4 rounded accent-[#20406A]"
										checked={firstCandidate.web_search === true}
										disabled={busy}
										on:change={(e) => {
											input.candidates[0].web_search = e.currentTarget.checked;
											notify();
										}}
									/>
									{$i18n.t('允许按需搜索资料')}
								</label>
							{/if}
							<label
								class="flex cursor-pointer items-center gap-2 border-t border-[#ECEFF3] pt-3 text-xs font-medium text-[#253448] dark:border-gray-800 dark:text-gray-200"
							>
								<input
									type="checkbox"
									class="h-4 w-4 rounded accent-[#20406A]"
									checked={input.image_reading_enabled !== false}
									disabled={busy}
									on:change={(e) => {
										input.image_reading_enabled = e.currentTarget.checked;
										notify();
									}}
								/>
								{$i18n.t('允许 AI 读取样稿图片 / PDF')}
							</label>
						{:else}
							<div class="flex flex-wrap items-center justify-between gap-2">
								<span class="text-sm font-semibold text-[#253448] dark:text-gray-100">
									{$i18n.t('对比模型')}
								</span>
								<span class="text-xs tabular-nums text-[#647084] dark:text-gray-400">
									{$i18n.t('已选 {{count}} / 3', { count: input.candidates.length })}
								</span>
							</div>

							<div class="flex flex-wrap gap-1.5">
								{#each models as model}
									{@const active = input.candidates.some((c) => c.model_id === model.id)}
									{@const disabled =
										busy ||
										(!active && input.candidates.length >= 3) ||
										(active && input.candidates.length === 1)}
									<button
										type="button"
										aria-pressed={active}
										{disabled}
										on:click={() => toggleCompareModel(model)}
										class={rwChoiceClass(active, true)}
									>
										{#if active}<span aria-hidden="true">✓</span>{/if}
										<span>{model.name}</span>
									</button>
								{/each}
							</div>

							<div
								class="divide-y divide-[#ECEFF3] border-t border-[#ECEFF3] dark:divide-gray-800 dark:border-gray-800"
							>
								{#each input.candidates as candidate}
									{@const model = findModel(candidate.model_id)}
									<div class="space-y-1.5 py-2.5 first:pt-3 last:pb-0">
										<div class="flex items-center justify-between gap-3">
											<span
												class="min-w-0 truncate text-xs font-semibold text-[#20406A] dark:text-sky-300"
											>
												{modelName(candidate.model_id)}
											</span>
											<select
												aria-label={`${modelName(candidate.model_id)} ${$i18n.t('深度思考')}`}
												class="w-36 shrink-0 {RW_FIELD_SM}"
												value={candidate.thinking}
												disabled={busy || !model?.capabilities?.reasoning}
												on:change={(e) => {
													candidate.thinking = e.currentTarget.value as AiCandidate['thinking'];
													notify();
												}}
											>
												{#each allowedThinkingLevels(model) as level}
													<option value={level}>{thinkingLabel(level, model, t)}</option>
												{/each}
											</select>
										</div>
										{#if searchAvailable}
											<label
												class="flex cursor-pointer items-center gap-1.5 text-[11px] text-[#647084] dark:text-gray-400"
											>
												<input
													type="checkbox"
													class="h-3.5 w-3.5 rounded accent-[#20406A]"
													checked={candidate.web_search === true}
													disabled={busy}
													on:change={(e) => {
														candidate.web_search = e.currentTarget.checked;
														notify();
													}}
												/>
												{$i18n.t('允许按需搜索资料')}
											</label>
										{/if}
									</div>
								{/each}
							</div>
							<label
								class="flex cursor-pointer items-center gap-2 border-t border-[#ECEFF3] pt-3 text-xs font-medium text-[#253448] dark:border-gray-800 dark:text-gray-200"
							>
								<input
									type="checkbox"
									class="h-4 w-4 rounded accent-[#20406A]"
									checked={input.image_reading_enabled !== false}
									disabled={busy}
									on:change={(e) => {
										input.image_reading_enabled = e.currentTarget.checked;
										notify();
									}}
								/>
								{$i18n.t('允许 AI 读取样稿图片 / PDF')}
							</label>
						{/if}
					</div>
				</div>
			{/if}
		</div>
	</div>

	{#if showActionFooter}
		<div
			class="shrink-0 border-t border-[#DCE2E9] bg-white/95 px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur sm:px-6 dark:border-gray-800 dark:bg-gray-900/95"
		>
			<div class="mx-auto flex max-w-screen-2xl flex-wrap items-center justify-between gap-3">
				<div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
					{#if unsaved}
						<span
							class="inline-flex items-center gap-1.5 font-medium text-amber-700 dark:text-amber-400"
						>
							<span class="h-1.5 w-1.5 rounded-full bg-[#FF6A45]"></span>
							{$i18n.t('有未保存修改')}
						</span>
					{:else if saved}
						<span role="status" class="font-medium text-emerald-700 dark:text-emerald-400">
							{$i18n.t('试教配置已保存')}
						</span>
					{/if}
					{#if reuseNotice}
						<span class="font-medium text-[#20406A] dark:text-sky-300">
							{reuseNotice}
						</span>
					{/if}
				</div>
				<div class="flex flex-wrap items-center gap-2">
					{#if showCollapse}
						<button type="button" class={RW_BTN_SECONDARY} on:click={() => dispatch('close')}>
							{$i18n.t('收起')}
						</button>
					{/if}
					<button
						type="button"
						class={RW_BTN_SECONDARY}
						disabled={saving || busy}
						on:click={() => dispatch('saveOnly')}
					>
						{$i18n.t('暂存配置')}
					</button>
					<button
						type="button"
						disabled={saving || busy}
						on:click={() => dispatch('run')}
						class={RW_BTN_PRIMARY}
					>
						{runLabel || $i18n.t('用当前配置测试')}
					</button>
				</div>
			</div>
		</div>
	{/if}
</div>
