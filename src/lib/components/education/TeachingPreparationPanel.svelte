<script lang="ts">
	import AssignmentChangeReason from './AssignmentChangeReason.svelte';
	import AuthoringSectionNav from './AuthoringSectionNav.svelte';
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	import Modal from '$lib/components/common/Modal.svelte';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import EduBadge from './EduBadge.svelte';
	import EduButton from './EduButton.svelte';
	import { disclosure } from '$lib/utils/disclosure';
	import { getContext, onMount, onDestroy } from 'svelte';
	import { page } from '$app/stores';
	import { goto, replaceState } from '$app/navigation';
	import { user } from '$lib/stores';
	import {
		createPreparationAutosave,
		loadDraft,
		type DraftBackup,
		type SaveState
	} from '$lib/utils/preparation-autosave';
	import {
		teachingApi,
		preparationAssignment,
		type AiCandidate,
		type Preparation,
		type SavedTeachingPlan,
		type TrialModelOption
	} from '$lib/apis/education/teaching';
	import { buildAssignmentPayload, type AssignmentDraft } from '$lib/utils/assignment-form';
	import type { TeachingConfig, ThinkingControl, ThinkingSetting } from '$lib/apis/education';
	import { toLocalDateTimeInput } from '$lib/utils/education';
	import { taskTypeLabel } from '$lib/utils/task-types';
	import {
		getAiCandidateErrors,
		getPreparationErrors,
		preparationErrorMessages
	} from '$lib/utils/teaching-preparation-form';
	import {
		allowedThinkingLevels,
		nonWhitespaceChars,
		stageLabel,
		thinkingLabel
	} from './trial/trial-helpers';
	import {
		RW_BTN_PRIMARY,
		RW_BTN_SECONDARY,
		RW_FIELD,
		RW_LABEL,
		RW_PAPER_SHEET,
		RW_SECTION_BADGE,
		RW_WARM_STRIP
	} from './authoring-styles';

	const i18n = getContext('i18n');
	const t = (key: string, options?: Record<string, unknown>) => $i18n.t(key, options);

	let confirmation: ConfirmDialog;

	export let draft: AssignmentDraft;
	export let selectedClassroomIds = new Set<string>();
	export let template: TeachingConfig;
	export let initialPreparation: Preparation | null = null;
	export let initialBackup: DraftBackup | undefined = undefined;
	export let ready = false;
	export let thinkingPolicy: { control: ThinkingControl; default: ThinkingSetting } | null = null;
	export let backHref: string | null = null;
	export let sections: Array<{ id: string; label: string; complete?: boolean }> = [];
	export let onNavigateSection: ((id: string) => void) | null = null;
	export let assignment: {
		id: string;
		classroom_id: string | null;
		config_revision: number;
	} | null = null;

	$: hasFormSlot = Boolean($$slots.form);

	let autosave: ReturnType<typeof createPreparationAutosave> | undefined;
	let saveState: SaveState = 'idle';
	let saveError = '';
	let localSafe = true;
	let disposed = false;
	let initializedMode = draft.taskMode;
	$: argument = draft.taskMode === 'revise_argument';

	const initialAssignment = preparationAssignment(
		draft,
		assignment ? [assignment.classroom_id!] : [...selectedClassroomIds]
	);

	let ai: AiCandidate = {
		web_search: false,
		prompt: template.prompt,
		model_id: '',
		thinking: 'model_default',
		template_version: template.version
	};
	let preparation: Preparation | null = null;
	let models: TrialModelOption[] = [];
	let versions: {
		id: string;
		revision: number;
		config: { ai: AiCandidate };
		change_summary: string;
		created_at?: number;
	}[] = [];
	let priorTrials: { id: string; created_at: number; model_id: string }[] = [];
	let savedPlans: SavedTeachingPlan[] = [];
	let plansLoaded = false;

	let busy = false;
	let loading = true;
	let searchAvailable = false;
	let initializationFailed = false;
	$: unavailable = busy || loading || initializationFailed;

	let status = '';
	let errors: string[] = [];
	let failedInput = '';
	let validationAttempted = false;
	let changeSummary = '';
	let confirmed = false;
	let confirmedInput = '';
	let publishKey = crypto.randomUUID();
	let savePayload: Preparation['payload'];
	let savedAiInput = '';

	let showGuide = false;
	let showVersionsModal = false;
	let showTrialsModal = false;
	let showPlansModal = false;
	let loadingPlans = false;

	$: selected = models.find((m) => m.id === ai.model_id);
	$: if (selected && !selected.capabilities?.reasoning) ai.thinking = 'model_default';
	$: if (selected?.thinking_support?.can_turn_off === false && ai.thinking === 'off')
		ai.thinking = 'model_default';
	$: if (selected?.thinking_support?.graded === false && ['low', 'high'].includes(ai.thinking))
		ai.thinking = 'medium';

	$: modelName = (id: string) => models.find((m) => m.id === id)?.name ?? (id || t('未选择'));
	$: modelById = (id: string) => models.find((m) => m.id === id);
	$: thinkingOptions = allowedThinkingLevels(selected);
	// 追问对话默认沿用主模型与主档位；选了别的模型才按那个模型的能力给档位。
	$: followUpSelected = models.find((m) => m.id === ai.follow_up_model_id);
	$: followUpThinkingModel = followUpSelected ?? selected;
	$: followUpThinkingOptions = allowedThinkingLevels(followUpThinkingModel);
	$: promptChars = nonWhitespaceChars(ai.prompt || '');

	$: fingerprintInput = JSON.stringify([draft, [...selectedClassroomIds], ai]);
	$: aiDirty = savedAiInput !== JSON.stringify([draft.title, draft.description, ai]);
	$: confirmationInput = JSON.stringify([fingerprintInput, changeSummary]);
	$: if (confirmedInput !== confirmationInput) confirmed = false;
	$: preparationErrors = getPreparationErrors(draft, ai, (key, options) => $i18n.t(key, options));
	$: savePayload = {
		assignment: preparationAssignment(
			draft,
			assignment ? [assignment.classroom_id!] : [...selectedClassroomIds]
		),
		ai
	};
	$: if (autosave && !loading && !disposed) autosave.observe(savePayload);
	$: if (!loading && initializedMode !== draft.taskMode) {
		initializedMode = draft.taskMode;
		ai = { ...ai, prompt: template.prompt, template_version: template.version };
	}
	$: visibleErrors = failedInput === confirmationInput ? errors : [];
	$: publishRequirements = [
		...preparationErrors,
		...(!assignment && !draft.title.trim() ? [$i18n.t('Assignment title is required.')] : []),
		...(!assignment && !selectedClassroomIds.size
			? [$i18n.t('At least one classroom is required')]
			: []),
		...(!assignment && (!draft.dueAt || !(new Date(draft.dueAt).getTime() > 0))
			? [$i18n.t('Assignment due time is required.')]
			: []),
		...(assignment && !changeSummary.trim() ? [$i18n.t('Describe the teaching change')] : []),
		...(!confirmed ? [$i18n.t('请先勾选上方的发布确认，再继续。')] : [])
	];

	$: hasCoverage = !aiDirty && (preparation?.coverage?.stages?.length ?? 0) > 0;
	$: allTrials = [
		...(preparation?.trials ?? []).map((item) => ({
			id: item.id,
			created_at: item.created_at,
			model_id: '',
			source: 'current' as const
		})),
		...priorTrials
			.filter((item) => !(preparation?.trials ?? []).some((tItem) => tItem.id === item.id))
			.map((item) => ({
				id: item.id,
				created_at: item.created_at,
				model_id: item.model_id,
				source: 'assignment' as const
			}))
	].sort((a, b) => b.created_at - a.created_at);

	const fail = (e: unknown, failureStatus: string) => {
		failedInput = confirmationInput;
		errors = preparationErrorMessages(e, (key, options) => $i18n.t(key, options));
		status = failureStatus;
	};

	onMount(async () => {
		try {
			const options = await teachingApi<{
				search_available?: boolean;
				models: TrialModelOption[];
				recommended_thinking: AiCandidate['thinking'];
				policy: { recommended_model_id: string | null };
			}>('/teacher/teaching-models').catch(() => ({
				models: [],
				recommended_thinking: 'model_default' as const,
				policy: { recommended_model_id: null },
				search_available: false
			}));
			models = options.models;
			searchAvailable = options.search_available === true;
			ai.model_id =
				options.policy.recommended_model_id ?? (models.length === 1 ? models[0].id : '');
			ai.thinking = options.recommended_thinking;
			if (assignment) {
				versions = await teachingApi(`/assignments/${assignment.id}/ai-revisions`);
				if (versions[0]) ai = structuredClone(versions[0].config.ai);
				priorTrials = await teachingApi(`/assignments/${assignment.id}/teaching-trials`);
			}
			const duplicateId = $page.url.searchParams.get('from');
			if (!assignment && duplicateId && argument && !$page.url.searchParams.has('preparation')) {
				const copied = await teachingApi<typeof versions>(
					`/assignments/${duplicateId}/ai-revisions`
				);
				if (copied[0]) ai = structuredClone(copied[0].config.ai);
			}
			let backup = initialBackup;
			preparation = initialPreparation;
			const id = $page.url.searchParams.get('preparation');
			if (id && !preparation && !backup) {
				const restored = await loadDraft($user!.id, id);
				preparation = restored.preparation;
				backup = restored.backup;
			}
			if (preparation || backup) {
				if (
					(backup?.assignmentId ?? preparation?.assignment_id ?? null) !== (assignment?.id ?? null)
				)
					throw new Error('Preparation does not belong to this assignment');
				ai = JSON.parse(JSON.stringify((backup?.payload ?? preparation!.payload).ai));
				if (preparation?.published) {
					preparation = null;
					backup = undefined;
				}
			}
			const activeModel = models.find((model) => model.id === ai.model_id);
			if (activeModel && !activeModel.capabilities?.reasoning) ai.thinking = 'model_default';
			if (activeModel?.thinking_support?.can_turn_off === false && ai.thinking === 'off')
				ai.thinking = 'model_default';
			if (activeModel?.thinking_support?.graded === false && ['low', 'high'].includes(ai.thinking))
				ai.thinking = 'medium';
			savedAiInput = JSON.stringify([draft.title, draft.description, ai]);
			if (disposed) return;
			autosave = createPreparationAutosave({
				owner: $user!.id,
				assignmentId: assignment?.id ?? null,
				initial: { assignment: initialAssignment, ai },
				preparation,
				backup,
				onId: (id) => {
					const url = new URL($page.url);
					url.searchParams.set('preparation', id);
					replaceState(url, {});
				},
				onChange: (state, saved, error, safe) => {
					if (
						saved &&
						preparation?.coverage &&
						savedAiInput === JSON.stringify([draft.title, draft.description, ai])
					) {
						saved.coverage = preparation.coverage;
						saved.trials = preparation.trials;
					}
					saveState = state;
					localSafe = safe ?? true;
					saveError = error
						? preparationErrorMessages(error, (key, options) => $i18n.t(key, options)).join('\n')
						: '';
					preparation = saved;
				}
			});
		} catch (e) {
			initializationFailed = true;
			fail(e, '加载失败');
		} finally {
			loading = false;
			ready = !initializationFailed;
		}
	});

	onDestroy(() => {
		disposed = true;
		autosave?.destroy();
	});

	function validateTrial() {
		validationAttempted = true;
		const checkErrors = getAiCandidateErrors(ai, (key, options) => $i18n.t(key, options));
		if (!draft.title.trim() || !draft.description.trim())
			checkErrors.push($i18n.t('Title and assignment requirements are required for a trial'));
		if (checkErrors.length) throw new Error(checkErrors.join('\n'));
	}

	async function save() {
		if (!autosave) throw new Error('加载失败');
		autosave.observe({
			assignment: preparationAssignment(
				draft,
				assignment ? [assignment.classroom_id!] : [...selectedClassroomIds]
			),
			ai
		});
		const saved = await autosave.flush();
		if (!saved) throw new Error('保存失败');
		preparation = saved;
		return saved;
	}

	async function run(operation: () => Promise<unknown>, failureStatus = '保存失败') {
		if (unavailable) return;
		busy = true;
		errors = [];
		try {
			await operation();
		} catch (e) {
			fail(e, failureStatus);
		} finally {
			busy = false;
		}
	}

	async function openTrialWorkbench(trialId?: string) {
		validateTrial();
		const saved = await save();
		const query = trialId ? `?trial=${encodeURIComponent(trialId)}` : '';
		await goto(`/teacher/preparations/${saved.id}/trial${query}`);
	}

	async function openPlansModal() {
		showPlansModal = true;
		if (plansLoaded) return;
		loadingPlans = true;
		try {
			savedPlans = await teachingApi<SavedTeachingPlan[]>('/teacher/saved-teaching-plans');
			plansLoaded = true;
		} catch (e) {
			fail(e, '加载方案库失败');
		} finally {
			loadingPlans = false;
		}
	}

	async function applySavedPlan(plan: SavedTeachingPlan) {
		if (
			!(await confirmation.ask({
				title: $i18n.t('载入常用方案'),
				message: $i18n.t('将用「{{name}}」的提示词与模型配置替换当前 AI 辅导设置，是否继续？', {
					name: plan.name
				}),
				confirmLabel: $i18n.t('确认载入')
			}))
		)
			return;
		ai = structuredClone(plan.config.ai);
		showPlansModal = false;
	}

	async function restoreVersion(revisionId: string) {
		const saved = await save();
		preparation = await teachingApi<Preparation>(
			`/teacher/teaching-preparations/${saved.id}/adopt-revision`,
			'POST',
			{ expected_revision: saved.revision, revision_id: revisionId }
		);
		ai = structuredClone(preparation.payload.ai);
		preparation = await teachingApi<Preparation>(`/teacher/teaching-preparations/${saved.id}`);
		savedAiInput = JSON.stringify([draft.title, draft.description, ai]);
		autosave?.accept(preparation);
		showVersionsModal = false;
	}

	async function publish() {
		if (publishRequirements.length) throw new Error(publishRequirements.join('\n'));
		const reviewedInput = confirmationInput;
		if (!argument) {
			const result = buildAssignmentPayload(
				draft,
				(key, options) => $i18n.t(key, options),
				thinkingPolicy?.control
			);
			if (result.error) throw new Error(result.error);
		}
		const saved = await save();
		if (reviewedInput !== confirmationInput) {
			throw new Error('保存期间内容发生变化，请核对后重新确认发布。');
		}
		status = '发布中';
		const result = await teachingApi<{ id: string }[]>(
			`/teacher/teaching-preparations/${saved.id}/publish`,
			'POST',
			{
				expected_revision: saved.revision,
				expected_config_revision: assignment?.config_revision ?? null,
				idempotency_key: publishKey,
				change_summary: changeSummary
			}
		);
		autosave?.published();
		await goto(
			result.length === 1 ? `/teacher/assignments/${result[0].id}` : '/teacher/assignments'
		);
	}
</script>

<svelte:window
	on:online={() => {
		if (autosave?.pending) void autosave.flush().catch(() => {});
	}}
	on:beforeunload={(event) => {
		if (autosave?.pending && !autosave.localSafe) {
			event.preventDefault();
			event.returnValue = '';
		}
	}}
/>

<div
	class={hasFormSlot
		? 'grid min-w-0 grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_19.5rem] lg:items-start'
		: 'space-y-5'}
>
	<div class="min-w-0 space-y-5">
		<slot name="form" />

		{#if argument}
			<section id="assignment-teaching" class="{RW_PAPER_SHEET} min-w-0 scroll-mt-4 space-y-4 p-5">
				<div class="flex flex-wrap items-start justify-between gap-3">
					<div class="min-w-0 space-y-1">
						<div class="flex items-center gap-2">
							{#if !assignment}
								<span class={RW_SECTION_BADGE} aria-hidden="true">5</span>
							{/if}
							<h2 class="text-sm font-semibold text-[#253448] dark:text-gray-100">
								{assignment ? $i18n.t('AI 辅导与试教') : `5 · ${$i18n.t('AI 辅导与试教')}`}
							</h2>
						</div>
						<p class="text-xs text-[#647084] dark:text-gray-400">
							{#if assignment}
								{$i18n.t('本区域独立管理 AI 辅导配置；题目、评分、反思和截止请在上方保存。')}
							{:else}
								{$i18n.t('配置本次作业的专属辅导提示词与模型，正式布置前可随时用样稿试教。')}
							{/if}
						</p>
					</div>

					{#if assignment}
						<div class="flex flex-wrap items-center gap-2">
							<EduBadge tone={versions[0] ? 'sky' : 'gray'} soft>
								{#if versions[0]}
									{$i18n.t('正在使用')} v{versions[0].revision} · {modelName(
										versions[0].config.ai.model_id
									)}
								{:else}
									{$i18n.t('尚未发布辅导版本')}
								{/if}
							</EduBadge>
							{#if versions.length}
								<button
									type="button"
									class={RW_BTN_SECONDARY}
									disabled={unavailable}
									on:click={() => (showVersionsModal = true)}
								>
									{$i18n.t('历史版本')} ({versions.length})
								</button>
							{/if}
							<a
								class="text-xs font-medium text-[#20406A] underline-offset-4 hover:underline dark:text-sky-300"
								href={$page.url.pathname}
								data-sveltekit-reload
							>
								{$i18n.t('重置为当前生效配置')}
							</a>
						</div>
					{/if}
				</div>

				<!-- 辅导提示词 -->
				<div class="space-y-1.5">
					<div class="flex flex-wrap items-center justify-between gap-2">
						<label
							for="preparation-prompt"
							class="text-xs font-medium text-[#4A596D] dark:text-gray-300"
						>
							{$i18n.t('你希望 AI 怎样辅导学生')}
						</label>
						<div class="flex flex-wrap items-center gap-3 text-xs">
							<span class="tabular-nums text-gray-400 dark:text-gray-500">
								{promptChars}
								{$i18n.t('字')}
							</span>
							<button
								type="button"
								class="inline-flex items-center gap-1 text-gray-600 hover:text-[#20406A] dark:text-gray-300 dark:hover:text-white"
								aria-expanded={showGuide}
								on:click={() => (showGuide = !showGuide)}
							>
								{$i18n.t('编写提示')}
								<DisclosureChevron open={showGuide} />
							</button>
							<button
								type="button"
								class="font-medium text-[#20406A] hover:underline disabled:opacity-50 dark:text-sky-300"
								disabled={unavailable}
								on:click={openPlansModal}
							>
								{$i18n.t('从方案库载入')}
							</button>
							<button
								type="button"
								class="font-medium text-[#20406A] hover:underline disabled:opacity-50 dark:text-sky-300"
								disabled={unavailable}
								on:click={async () => {
									if (
										await confirmation.ask({
											title: $i18n.t('恢复推荐版本'),
											message: `${$i18n.t('将替换为以下推荐提示词，是否继续？')}\n\n${template.prompt}`,
											confirmLabel: $i18n.t('确认替换')
										})
									)
										ai = { ...ai, prompt: template.prompt, template_version: template.version };
								}}
							>
								{$i18n.t('恢复推荐版本')}
							</button>
						</div>
					</div>

					<div use:disclosure={showGuide}>
						<div
							class="{RW_WARM_STRIP} px-3.5 py-2.5 text-xs leading-relaxed text-[#253448] dark:text-gray-300"
						>
							{$i18n.t(
								'写明辅导目标、判断依据、表达方式和示例。这里的完整原文就是本次作业的辅导提示词，系统不会额外拼接隐藏的评判规则。'
							)}
						</div>
					</div>

					<textarea
						id="preparation-prompt"
						class="min-h-52 w-full leading-relaxed {RW_FIELD}"
						bind:value={ai.prompt}
						disabled={unavailable}
						aria-invalid={validationAttempted && (!ai.prompt.trim() || ai.prompt.length > 65000)}
						aria-describedby={validationAttempted && !ai.prompt.trim()
							? 'preparation-prompt-error'
							: undefined}
					></textarea>
					{#if validationAttempted && !ai.prompt.trim()}
						<p id="preparation-prompt-error" class="text-xs text-red-600 dark:text-red-400">
							{$i18n.t('请填写辅导提示词。')}
						</p>
					{/if}
				</div>

				<!-- 模型、思考与资料搜索同行布局 -->
				<div class="grid gap-4 md:grid-cols-2">
					<div class="space-y-1">
						<label for="preparation-model" class={RW_LABEL}>
							{$i18n.t('本次作业的辅导模型')}
						</label>
						<select
							id="preparation-model"
							class="w-full {RW_FIELD}"
							bind:value={ai.model_id}
							disabled={unavailable}
							aria-invalid={validationAttempted && !ai.model_id}
							aria-describedby={validationAttempted && !ai.model_id
								? 'preparation-model-error'
								: undefined}
						>
							<option value="">{$i18n.t('请选择模型')}</option>
							{#each models as model}
								<option value={model.id}>{model.name}</option>
							{/each}
						</select>
						{#if validationAttempted && !ai.model_id}
							<p id="preparation-model-error" class="text-xs text-red-600 dark:text-red-400">
								{$i18n.t('请选择本次作业的辅导模型。')}
							</p>
						{:else}
							<p class="text-[11px] text-[#647084] dark:text-gray-400">
								{$i18n.t('固定用于初次阅读、多轮交流和修改复看，学生不可更换。')}
							</p>
						{/if}
					</div>

					<div class="space-y-1">
						<label for="preparation-thinking" class={RW_LABEL}>
							{$i18n.t('深度思考')}
						</label>
						<select
							id="preparation-thinking"
							class="w-full {RW_FIELD}"
							bind:value={ai.thinking}
							disabled={unavailable || !selected?.capabilities?.reasoning}
						>
							{#each thinkingOptions as level}
								<option value={level}>{thinkingLabel(level, selected, t)}</option>
							{/each}
						</select>
						<p class="text-[11px] text-[#647084] dark:text-gray-400">
							{#if selected && !selected.capabilities?.reasoning}
								{$i18n.t('当前所选模型未开启思考档位控制，将按模型默认运行。')}
							{:else}
								{$i18n.t('初次阅读建议选「低」或「中」，兼顾判断准确度与响应速度。')}
							{/if}
						</p>
					</div>

					<div class="space-y-1">
						<label for="preparation-follow-up-model" class={RW_LABEL}>
							{$i18n.t('追问对话模型')}
						</label>
						<select
							id="preparation-follow-up-model"
							class="w-full {RW_FIELD}"
							value={ai.follow_up_model_id ?? ''}
							disabled={unavailable}
							on:change={(event) => {
								const value = event.currentTarget.value;
								ai.follow_up_model_id = value || null;
								if (!value) ai.follow_up_thinking_level = null;
							}}
						>
							<option value="">{$i18n.t('同辅导模型（默认）')}</option>
							{#each models as model}
								<option value={model.id}>{model.name}</option>
							{/each}
						</select>
						<p class="text-[11px] text-[#647084] dark:text-gray-400">
							{$i18n.t('仅用于学生的日常追问对话；初次阅读与复看始终用上面的辅导模型。')}
						</p>
					</div>

					<div class="space-y-1">
						<label for="preparation-follow-up-thinking" class={RW_LABEL}>
							{$i18n.t('追问对话思考档位')}
						</label>
						<select
							id="preparation-follow-up-thinking"
							class="w-full {RW_FIELD}"
							value={ai.follow_up_thinking_level ?? ''}
							disabled={unavailable || !followUpThinkingModel?.capabilities?.reasoning}
							on:change={(event) => {
								const value = event.currentTarget.value;
								ai.follow_up_thinking_level = value ? (value as AiCandidate['thinking']) : null;
							}}
						>
							<option value="">{$i18n.t('同辅导模型档位（默认）')}</option>
							{#each followUpThinkingOptions as level}
								<option value={level}>
									{thinkingLabel(level, followUpThinkingModel, t)}
								</option>
							{/each}
						</select>
						<p class="text-[11px] text-[#647084] dark:text-gray-400">
							{#if followUpThinkingModel && !followUpThinkingModel.capabilities?.reasoning}
								{$i18n.t('当前所选模型未开启思考档位控制，将按模型默认运行。')}
							{:else}
								{$i18n.t('追问对话可以选更快的档位，响应更及时。')}
							{/if}
						</p>
					</div>
				</div>

				{#if !models.length}
					<div
						role="alert"
						class="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300"
					>
						{$i18n.t('管理员尚未开放教学模型，请先配置教学模型清单。')}
					</div>
				{/if}

				{#if searchAvailable}
					<label
						class="flex cursor-pointer items-center justify-between gap-4 rounded-lg border border-[#E5EAF0] bg-[#FAFBFD] px-3.5 py-2.5 dark:border-gray-800 dark:bg-gray-900/60"
					>
						<span class="text-xs font-medium text-[#253448] dark:text-gray-100">
							{$i18n.t('允许按需搜索资料')}
						</span>
						<input
							type="checkbox"
							class="h-4 w-4 accent-[#20406A]"
							checked={ai.web_search === true}
							on:change={(event) => {
								ai.web_search = event.currentTarget.checked;
							}}
							disabled={unavailable}
						/>
					</label>
				{/if}

				<!-- 试教行动引导横条 -->
				<div class="{RW_WARM_STRIP} flex flex-wrap items-center justify-between gap-3 p-3.5">
					<div class="min-w-0 flex-1 space-y-1">
						<div class="flex flex-wrap items-center gap-2">
							<span class="text-xs font-semibold text-[#20406A] dark:text-gray-100">
								{$i18n.t('用样稿试教')}
							</span>
							{#if hasCoverage}
								<EduBadge tone="emerald" soft>
									{$i18n.t('当前配置已试教')}：{(preparation?.coverage?.stages ?? [])
										.map((s) => stageLabel(s, t))
										.join('、')}
								</EduBadge>
							{:else if preparation?.coverage?.stages?.length && aiDirty}
								<EduBadge tone="amber" soft>{$i18n.t('配置已变化，建议重新试教')}</EduBadge>
							{:else}
								<EduBadge tone="gray" soft>{$i18n.t('尚未试教')}</EduBadge>
							{/if}
						</div>
						<p class="text-xs leading-relaxed text-[#647084] dark:text-gray-400">
							{$i18n.t(
								'以真实学生视角预演初读反馈与多轮追问，支持横向对比多模型或提示词 A/B；试教记录仅本人可见。'
							)}
						</p>
					</div>

					<div class="flex flex-wrap items-center gap-2">
						{#if allTrials.length}
							<button
								type="button"
								class={RW_BTN_SECONDARY}
								disabled={unavailable}
								on:click={() => (showTrialsModal = true)}
							>
								{$i18n.t('试教记录')} ({allTrials.length})
							</button>
						{/if}
						<button
							type="button"
							class={RW_BTN_PRIMARY}
							disabled={unavailable}
							on:click={() => run(() => openTrialWorkbench(), '试教未能开始')}
						>
							{$i18n.t('进入试教工作台')}
						</button>
					</div>
				</div>

				{#if visibleErrors.length && status !== '发布失败'}
					<div
						role="alert"
						class="space-y-1 whitespace-pre-line rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
					>
						{#each visibleErrors as message}<p>{message}</p>{/each}
					</div>
				{/if}

				{#if assignment}
					<AssignmentChangeReason
						id="teaching-change-reason"
						bind:value={changeSummary}
						disabled={unavailable}
					/>
				{/if}
			</section>
		{/if}
	</div>

	<!-- 右侧 Sticky 总控栏（Split 模式）或独立底部发布卡（Standalone 模式） -->
	<aside class={hasFormSlot ? 'min-w-0 space-y-3 lg:sticky lg:top-4' : 'min-w-0'}>
		{#if hasFormSlot && sections.length}
			<div class="{RW_PAPER_SHEET} p-3.5">
				<div
					class="mb-2 px-1 text-[11px] font-semibold uppercase tracking-wider text-[#647084] dark:text-gray-400"
				>
					{$i18n.t('Sections')}
				</div>
				<AuthoringSectionNav
					{sections}
					on:select={(e) => {
						if (onNavigateSection) onNavigateSection(e.detail);
					}}
				/>
			</div>
		{/if}

		<!-- 统一草稿自动保存与发布区 -->
		<div class="{RW_PAPER_SHEET} min-w-0 space-y-3.5 p-4">
			<!-- 自动保存状态条 -->
			<div
				class="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500 dark:text-gray-400"
				aria-live="polite"
			>
				<div class="flex items-center gap-2" role="status">
					<span
						aria-hidden="true"
						class="inline-block h-2 w-2 shrink-0 rounded-full {saveState === 'saving'
							? 'animate-pulse bg-amber-500'
							: saveState === 'saved'
								? 'bg-emerald-500'
								: saveState === 'failed' || saveState === 'conflict'
									? 'bg-red-500'
									: 'bg-gray-300 dark:bg-gray-600'}"
					></span>
					<span>
						{$i18n.t(
							loading
								? 'Loading...'
								: saveState === 'saving'
									? '正在自动保存…'
									: saveState === 'saved'
										? '已自动保存草稿'
										: saveState === 'failed' || saveState === 'conflict'
											? '自动保存失败'
											: '编辑后自动保存草稿，仅自己可见。'
						)}
					</span>
				</div>

				{#if !localSafe}
					<span class="text-amber-700 dark:text-amber-400">
						{$i18n.t('浏览器无法保留备份，请等待保存成功后离开。')}
					</span>
				{/if}
			</div>

			{#if saveError}
				<div
					class="space-y-1.5 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
				>
					<p role="alert" class="whitespace-pre-line">{saveError}</p>
					{#if localSafe}
						<p class="text-red-600/80 dark:text-red-300/80">
							{$i18n.t('当前内容已保留在此浏览器，可从作业列表继续编辑。')}
						</p>
					{/if}
					<div class="pt-1">
						{#if saveState === 'conflict'}
							<button
								type="button"
								class={RW_BTN_SECONDARY}
								on:click={() => void autosave?.copyAfterConflict().catch(() => {})}
							>
								{$i18n.t('保留为另一份草稿')}
							</button>
						{:else}
							<button
								type="button"
								class={RW_BTN_SECONDARY}
								on:click={() => void autosave?.flush().catch(() => {})}
							>
								{$i18n.t('重试保存')}
							</button>
						{/if}
					</div>
				</div>
			{/if}

			{#if !loading && !initializationFailed && !preparation?.published}
				<div class="space-y-3 border-t border-[#ECEFF3] pt-3 dark:border-gray-800">
					<!-- 紧凑配置摘要 -->
					<div class="space-y-1.5 text-xs">
						<div class="truncate font-semibold text-[#253448] dark:text-gray-100">
							{draft.title.trim() || $i18n.t('未命名作业')}
						</div>
						<div
							class="flex flex-wrap items-center gap-1.5 text-[11px] text-[#647084] dark:text-gray-400"
						>
							<EduBadge tone="gray" soft>{$i18n.t(taskTypeLabel(draft.taskMode))}</EduBadge>
							<EduBadge tone="gray" soft>
								{$i18n.t('班级')}：{assignment ? 1 : selectedClassroomIds.size}
							</EduBadge>
							<EduBadge tone="gray" soft>{draft.scoreMax || '0'} {$i18n.t('pts')}</EduBadge>
							{#if argument}
								<EduBadge tone="gray" soft>{modelName(ai.model_id)}</EduBadge>
								<EduBadge tone="gray" soft>
									{$i18n.t('深度思考')}：{thinkingLabel(ai.thinking, selected, t)}
								</EduBadge>
								{#if ai.follow_up_model_id || ai.follow_up_thinking_level}
									<EduBadge tone="gray" soft>
										{$i18n.t('追问对话模型')}：{ai.follow_up_model_id
											? modelName(ai.follow_up_model_id)
											: $i18n.t('同辅导模型')}
									</EduBadge>
									{#if ai.follow_up_thinking_level}
										<EduBadge tone="gray" soft>
											{$i18n.t('追问对话思考档位')}：{thinkingLabel(
												ai.follow_up_thinking_level,
												followUpThinkingModel,
												t
											)}
										</EduBadge>
									{/if}
								{/if}
							{/if}
						</div>
						<div class="text-[11px] text-[#647084] dark:text-gray-400">
							{$i18n.t('Due At')}：{(assignment && preparation?.payload.assignment.due_at
								? toLocalDateTimeInput(preparation?.payload.assignment.due_at)
								: draft.dueAt) || $i18n.t('尚未设置截止时间')}
						</div>
					</div>

					<label
						class="flex cursor-pointer items-start gap-2 text-xs leading-relaxed text-[#253448] dark:text-gray-200"
					>
						<input
							type="checkbox"
							class="mt-0.5 h-4 w-4 shrink-0 rounded accent-[#20406A]"
							checked={confirmed}
							on:change={(event) => {
								confirmed = event.currentTarget.checked;
								confirmedInput = confirmationInput;
							}}
							disabled={unavailable}
							aria-describedby={publishRequirements.length
								? 'preparation-publish-requirements'
								: undefined}
						/>
						<span>
							{$i18n.t(
								argument
									? '已核对当前配置及试教覆盖情况，按当前配置发布。'
									: '已核对作业内容，正式布置给学生。'
							)}
						</span>
					</label>

					{#if publishRequirements.length}
						<div
							id="preparation-publish-requirements"
							aria-live="polite"
							class="rounded-lg border border-amber-200/80 bg-amber-50/75 px-3 py-2.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-300"
						>
							<p class="font-medium">{$i18n.t('发布前还需完成：')}</p>
							<ul class="mt-1 list-disc space-y-0.5 pl-4">
								{#each publishRequirements as requirement}
									<li>{requirement}</li>
								{/each}
							</ul>
						</div>
					{/if}

					{#if visibleErrors.length && status === '发布失败'}
						<div
							role="alert"
							class="space-y-1 whitespace-pre-line rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
						>
							{#each visibleErrors as message}<p>{message}</p>{/each}
						</div>
					{/if}

					<div class="flex flex-col gap-2 pt-0.5">
						<button
							type="button"
							class="{RW_BTN_PRIMARY} w-full"
							disabled={unavailable || saveState === 'conflict' || publishRequirements.length > 0}
							aria-describedby={publishRequirements.length
								? 'preparation-publish-requirements'
								: undefined}
							on:click={() => run(publish, '发布失败')}
						>
							{$i18n.t(
								busy && status === '发布中' ? '发布中' : assignment ? '应用新版本' : '正式布置'
							)}
						</button>
						{#if backHref}
							<button
								type="button"
								class="{RW_BTN_SECONDARY} w-full"
								on:click={() => goto(backHref!)}
							>
								{$i18n.t('返回作业列表')}
							</button>
						{/if}
					</div>
				</div>
			{/if}
		</div>
	</aside>
</div>

<!-- 历史辅导版本弹窗 -->
<Modal
	bind:show={showVersionsModal}
	size="lg"
	title={$i18n.t('历史辅导版本')}
	bodyClassName="space-y-3"
>
	{#if versions.length}
		{#each versions as version}
			<div class="space-y-2 rounded-2xl border border-[#DCE2E9] p-4 dark:border-gray-700">
				<div class="flex flex-wrap items-center justify-between gap-2">
					<div class="flex flex-wrap items-center gap-2 text-sm font-medium">
						<EduBadge tone="sky">v{version.revision}</EduBadge>
						<span>{modelName(version.config.ai.model_id)}</span>
						<EduBadge tone="gray">
							{thinkingLabel(version.config.ai.thinking, modelById(version.config.ai.model_id), t)}
						</EduBadge>
						{#if searchAvailable || version.config.ai.web_search}
							<EduBadge tone="gray">
								{$i18n.t(version.config.ai.web_search ? '资料搜索开启' : '资料搜索关闭')}
							</EduBadge>
						{/if}
					</div>
					<EduButton
						size="sm"
						disabled={unavailable}
						on:click={() => run(() => restoreVersion(version.id))}
					>
						{$i18n.t('以此版本准备新方案')}
					</EduButton>
				</div>
				{#if version.change_summary}
					<p class="text-xs text-gray-500 dark:text-gray-400">
						{$i18n.t('修改说明')}：{version.change_summary}
					</p>
				{/if}
				<pre
					class="max-h-48 overflow-auto whitespace-pre-wrap rounded-xl bg-gray-50 p-3 text-xs leading-relaxed text-gray-700 dark:bg-gray-900 dark:text-gray-300">{version
						.config.ai.prompt}</pre>
			</div>
		{/each}
	{:else}
		<p class="text-sm text-gray-500">{$i18n.t('暂无历史辅导版本。')}</p>
	{/if}
</Modal>

<!-- 历史试教记录弹窗 -->
<Modal bind:show={showTrialsModal} size="md" title={$i18n.t('试教记录')} bodyClassName="space-y-2">
	<p class="text-xs text-gray-500 dark:text-gray-400">
		{$i18n.t('选择一条试教记录，在工作台中回看反馈或从该节点继续测试新方案。')}
	</p>
	{#each allTrials as trial}
		<div
			class="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#DCE2E9] px-4 py-3 dark:border-gray-700"
		>
			<div class="min-w-0 space-y-0.5">
				<div class="text-sm font-medium text-[#253448] dark:text-gray-100">
					{new Date(trial.created_at * 1000).toLocaleString()}
				</div>
				{#if trial.model_id}
					<div class="text-xs text-gray-500 dark:text-gray-400">{modelName(trial.model_id)}</div>
				{/if}
			</div>
			<EduButton
				size="sm"
				disabled={unavailable}
				on:click={() => {
					showTrialsModal = false;
					void run(() => openTrialWorkbench(trial.id), '试教未能开始');
				}}
			>
				{$i18n.t('打开试教')}
			</EduButton>
		</div>
	{/each}
</Modal>

<!-- 从常用方案库载入弹窗 -->
<Modal bind:show={showPlansModal} size="lg" title={$i18n.t('常用方案库')} bodyClassName="space-y-3">
	{#if loadingPlans}
		<p class="text-sm text-gray-500">{$i18n.t('加载中…')}</p>
	{:else if !savedPlans.length}
		<p class="py-6 text-center text-sm text-gray-500">
			{$i18n.t('还没有收藏的常用方案。在试教工作台中获得满意反馈后，可点击「收藏到方案库」。')}
		</p>
	{:else}
		{#each savedPlans as plan}
			<div class="space-y-2 rounded-2xl border border-[#DCE2E9] p-4 dark:border-gray-700">
				<div class="flex flex-wrap items-center justify-between gap-2">
					<div class="min-w-0">
						<div class="font-medium text-[#253448] dark:text-gray-100">{plan.name}</div>
						<div class="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-gray-500">
							<span>{modelName(plan.config.ai.model_id)}</span>
							<span>·</span>
							<span>
								{thinkingLabel(plan.config.ai.thinking, modelById(plan.config.ai.model_id), t)}
							</span>
							{#if searchAvailable || plan.config.ai.web_search}
								<span>·</span>
								<span>
									{$i18n.t(plan.config.ai.web_search ? '资料搜索开启' : '资料搜索关闭')}
								</span>
							{/if}
						</div>
					</div>
					<EduButton size="sm" variant="primary" on:click={() => applySavedPlan(plan)}>
						{$i18n.t('载入此方案')}
					</EduButton>
				</div>
				<pre
					class="max-h-36 overflow-auto whitespace-pre-wrap rounded-xl bg-gray-50 p-3 text-xs leading-relaxed text-gray-700 dark:bg-gray-900 dark:text-gray-300">{plan
						.config.ai.prompt}</pre>
			</div>
		{/each}
	{/if}
</Modal>

<ConfirmDialog bind:this={confirmation} />
