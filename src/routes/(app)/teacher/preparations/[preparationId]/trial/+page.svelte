<script lang="ts">
	import { getContext, onMount, tick } from 'svelte';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { toast } from 'svelte-sonner';
	import {
		teachingApi,
		trialAction,
		type AiCandidate,
		type Preparation,
		type SavedTeachingPlan,
		type TeachingComparisonGroup,
		type TeachingWorkbench,
		type Trial,
		type TrialModelOption,
		type WorkbenchInput
	} from '$lib/apis/education/teaching';
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import Modal from '$lib/components/common/Modal.svelte';
	import XMark from '$lib/components/icons/XMark.svelte';
	import EduBadge from '$lib/components/education/EduBadge.svelte';
	import EduButton from '$lib/components/education/EduButton.svelte';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import {
		RW_BTN_PRIMARY_SM,
		RW_BTN_SECONDARY,
		RW_CANVAS_BG,
		RW_PAPER_SHEET
	} from '$lib/components/education/authoring-styles';
	import { EDU_FIELD_CLASS } from '$lib/components/education/styles';
	import AdoptConfigModal from '$lib/components/education/trial/AdoptConfigModal.svelte';
	import SavedPlansDrawer from '$lib/components/education/trial/SavedPlansDrawer.svelte';
	import TrialComposer from '$lib/components/education/trial/TrialComposer.svelte';
	import TrialConfigPanel from '$lib/components/education/trial/TrialConfigPanel.svelte';
	import TrialHistoryDrawer from '$lib/components/education/trial/TrialHistoryDrawer.svelte';
	import TrialLaneCard from '$lib/components/education/trial/TrialLaneCard.svelte';
	import TrialSampleEditor from '$lib/components/education/trial/TrialSampleEditor.svelte';
	import {
		PRESET_REVIEW_MESSAGE,
		configMatches,
		deriveMode,
		explainTrialError,
		findReusableLanes,
		nonWhitespaceChars,
		thinkingLabel,
		type TrialLane,
		type TrialMode
	} from '$lib/components/education/trial/trial-helpers';
	import { teachingTrialStatus } from '$lib/utils/teaching-trial-status';

	const i18n = getContext('i18n');
	const t = (key: string, options?: Record<string, unknown>) => $i18n.t(key, options);

	let confirmation: ConfirmDialog;

	let loading = true;
	let loadError = '';
	let work: TeachingWorkbench | null = null;
	let preparation: Preparation | null = null;
	let models: TrialModelOption[] = [];
	let searchAvailable = false;
	let groups: TeachingComparisonGroup[] = [];
	let plans: SavedTeachingPlan[] = [];

	let input: WorkbenchInput = {
		comparison_mode: 'models',
		title: '',
		description: '',
		candidates: [],
		sample: '',
		sample_json: null,
		sample_material_ids: [],
		image_reading_enabled: true
	};
	let mode: TrialMode = 'single';
	let current: TeachingComparisonGroup | null = null;
	let lanes: TrialLane[] = [];
	let activeLaneIndex = 0;
	let collapsed: Record<string, boolean> = {};
	let recipient = 'all';
	let message = '';
	let error = '';

	let saving = false;
	let saved = false;
	let runKey: string | null = null;
	let sourceBranch: { source_trial_id: string; source_sequence: number } | null = null;

	// 面板与弹窗状态
	let configOpen = false;
	let showHistoryModal = false;
	let showPlansModal = false;
	let showSampleModal = false;
	let mobileTab: 'chat' | 'sample' = 'chat';

	const MIN_ANCHORED_DRAWER_HEIGHT = 340;
	let workbenchHeaderEl: HTMLElement | null = null;
	let drawerMaxHeightPx: number | null = null;
	let drawerFullScreen = false;
	let drawerViewportHeightPx: number | null = null;

	function updateDrawerMetrics() {
		if (typeof window === 'undefined' || !configOpen) return;
		const viewportHeight = Math.floor(window.visualViewport?.height ?? window.innerHeight);
		if (!viewportHeight) return;
		const headerBottom = workbenchHeaderEl
			? Math.max(0, Math.ceil(workbenchHeaderEl.getBoundingClientRect().bottom))
			: 0;
		if (headerBottom <= 0) {
			drawerFullScreen = false;
			drawerMaxHeightPx = null;
			drawerViewportHeightPx = null;
			return;
		}
		const available = Math.floor(viewportHeight - headerBottom);
		if (available < MIN_ANCHORED_DRAWER_HEIGHT) {
			drawerFullScreen = true;
			drawerViewportHeightPx = viewportHeight;
			drawerMaxHeightPx = viewportHeight;
		} else {
			drawerFullScreen = false;
			drawerViewportHeightPx = null;
			drawerMaxHeightPx = available;
		}
	}

	function observeHeader(node: HTMLElement) {
		workbenchHeaderEl = node;
		const ro =
			typeof ResizeObserver !== 'undefined'
				? new ResizeObserver(() => {
						if (configOpen) updateDrawerMetrics();
					})
				: null;
		ro?.observe(node);
		if (configOpen) updateDrawerMetrics();
		return {
			destroy() {
				ro?.disconnect();
				if (workbenchHeaderEl === node) workbenchHeaderEl = null;
			}
		};
	}

	$: if (configOpen) {
		void [mode, dirty, error, sourceBranch, input.candidates.length];
		tick().then(updateDrawerMetrics);
	} else {
		drawerFullScreen = false;
		drawerMaxHeightPx = null;
		drawerViewportHeightPx = null;
	}

	$: configSummaryText = input.candidates
		.map((candidate, idx) => {
			const prefix = mode === 'prompts' ? `${String.fromCharCode(65 + idx)}: ` : '';
			return `${prefix}${modelName(candidate.model_id)} · ${thinkingLabel(candidate.thinking, findModel(candidate.model_id), t)}`;
		})
		.join(' / ');
	$: promptCharCount = nonWhitespaceChars(input.candidates[0]?.prompt ?? '');

	// 收藏方案弹窗
	let showSavePlanModal = false;
	let savePlanTarget: TrialLane | null = null;
	let savePlanName = '';
	let savePlanError = '';
	let savingPlan = false;

	// 一步应用回作业弹窗（支持直接应用试教列，或应用方案库里的方案）
	let showAdoptModal = false;
	let adoptSource:
		| { kind: 'trial'; lane: TrialLane }
		| { kind: 'plan'; plan: SavedTeachingPlan }
		| null = null;
	let adoptIncludeTask = true;
	let adoptKey: string | null = null;
	let adoptError = '';
	let adoptingBusy = false;

	$: findModel = (id: string) => models.find((m) => m.id === id);
	$: modelName = (id: string) => findModel(id)?.name ?? id;

	$: returnUrl = preparation?.assignment_id
		? `/teacher/assignments/${preparation.assignment_id}/settings?preparation=${preparation.id}`
		: `/teacher/assignments/new?preparation=${preparation?.id ?? ''}`;

	$: draftMinChars = preparation?.payload?.assignment?.draft_min_chars ?? 0;
	$: busy = lanes.some((l) => l.busy || Boolean(l.trial.state.running_event_id));
	$: unsaved = !!work && JSON.stringify(input) !== JSON.stringify(work.payload);
	$: dirty = !!current && !configMatches(input, current.payload);
	$: expanded = lanes.filter((l) => !collapsed[l.trial.id]);

	$: sendTargets = lanes.filter(
		(l) =>
			(recipient === 'all' || recipient === l.trial.id) &&
			l.trial.state.baseline !== null &&
			l.trial.state.status !== 'finished'
	);
	$: targetBusy = sendTargets.some((l) => l.busy || Boolean(l.trial.state.running_event_id));
	$: sampleChanged = sendTargets.some(
		(l) =>
			l.trial.state.draft !== input.sample ||
			(input.sample_json != null &&
				JSON.stringify(l.trial.state.draft_json ?? null) !== JSON.stringify(input.sample_json))
	);
	$: hasStarted = lanes.some((l) => l.trial.state.baseline !== null);
	$: activeBaseline = lanes[0]?.trial.state.baseline ?? null;
	$: activeBaselineJson = lanes[0]?.trial.state.baseline_json ?? null;
	$: sampleHasImages = JSON.stringify(input.sample_json ?? null).includes('"writingImage"');
	$: isCompareLayout = mode !== 'single' || lanes.length > 1;
	$: hasAnyModalOpen =
		showSampleModal || showHistoryModal || showPlansModal || showSavePlanModal || showAdoptModal;
	$: reusableLanes = !sourceBranch && dirty ? findReusableLanes(input, lanes) : [];
	$: reusableTrialIds = reusableLanes.map((l) => l.trial.id);
	$: freshCandidateCount = Math.max(0, input.candidates.length - reusableLanes.length);
	$: reuseNotice = reusableLanes.length
		? freshCandidateCount > 0
			? $i18n.t('将沿用已完成的 {{names}} 初读结果，仅生成新增 {{count}} 项', {
					names: reusableLanes.map((l) => laneTitle(l)).join('、'),
					count: freshCandidateCount
				})
			: $i18n.t('将直接沿用已完成的 {{names}} 初读结果，无需重新生成', {
					names: reusableLanes.map((l) => laneTitle(l)).join('、')
				})
		: '';
	$: drawerRunLabel = sourceBranch
		? $i18n.t('从所选节点开始测试')
		: reusableLanes.length > 0
			? freshCandidateCount === 0
				? $i18n.t('直接对比已有结果')
				: mode === 'prompts'
					? $i18n.t('仅测试新增 {{count}} 个方案', { count: freshCandidateCount })
					: $i18n.t('仅测试新增 {{count}} 个模型', { count: freshCandidateCount })
			: isCompareLayout
				? $i18n.t('开始并行测试')
				: hasStarted
					? $i18n.t('用新配置重新初读')
					: $i18n.t('保存并开始初读');
	$: headerDirtyRunLabel = reusableLanes.length > 0 ? drawerRunLabel : $i18n.t('用新配置重新测试');

	// 检查工作台当前编辑是否与作业草稿存在未应用的差异
	$: differsFromPreparation = (() => {
		if (!preparation || !input.candidates.length) return false;
		const prepAi = preparation.payload.ai;
		const first = input.candidates[0];
		return (
			prepAi.prompt !== first.prompt ||
			prepAi.model_id !== first.model_id ||
			prepAi.thinking !== first.thinking ||
			(prepAi.web_search === true) !== (first.web_search === true) ||
			(!preparation.assignment_id &&
				((preparation.payload.assignment.title || '') !== input.title ||
					(preparation.payload.assignment.description || '') !== input.description))
		);
	})();

	const touch = () => {
		lanes = [...lanes];
	};

	function laneTitle(lane: TrialLane): string {
		const index = lanes.indexOf(lane);
		const prefix =
			current?.payload.comparison_mode === 'prompts'
				? `${$i18n.t('方案')} ${String.fromCharCode(65 + Math.max(0, index))} · `
				: '';
		return prefix + modelName(lane.trial.config.ai.model_id);
	}

	function chooseGroup(group: TeachingComparisonGroup) {
		current = group;
		recipient = 'all';
		collapsed = {};
		activeLaneIndex = 0;
		lanes = group.trials.map((trial) => ({ trial, busy: false, partial: '', error: '' }));
		if (
			(group.trials[0]?.state?.draft || group.trials[0]?.state?.draft_json) &&
			!input.sample.trim() &&
			!sampleHasImages
		) {
			input = {
				...input,
				sample: group.trials[0].state.draft,
				sample_json: group.trials[0].state.draft_json ?? null,
				sample_material_ids: group.trials[0].state.material_ids ?? []
			};
		}
	}

	async function refreshLane(lane: TrialLane) {
		lane.trial = await teachingApi<Trial>(`/teacher/teaching-trials/${lane.trial.id}`);
		groups = groups.map((group) => ({
			...group,
			trials: group.trials.map((trial) => (trial.id === lane.trial.id ? lane.trial : trial))
		}));
		if (current) {
			current = groups.find((group) => group.id === current!.id) ?? current;
		}
		touch();
	}

	onMount(() => {
		let disposed = false;
		let timer: ReturnType<typeof setTimeout>;

		async function poll() {
			if (disposed) return;
			await Promise.all(
				lanes
					.filter((l) => !l.busy && l.trial.state.running_event_id)
					.map((l) =>
						refreshLane(l).catch((e) => {
							l.error = explainTrialError(e);
							touch();
						})
					)
			);
			if (!disposed) timer = setTimeout(poll, 2000);
		}

		(async () => {
			try {
				const preparationId = $page.params.preparationId;
				const requestedTrialId = $page.url.searchParams.get('trial');

				const [prepData, options, savedPlansList] = await Promise.all([
					teachingApi<Preparation>(`/teacher/teaching-preparations/${preparationId}`),
					teachingApi<{ models: TrialModelOption[]; search_available?: boolean }>(
						'/teacher/teaching-models'
					),
					teachingApi<SavedTeachingPlan[]>('/teacher/saved-teaching-plans')
				]);
				preparation = prepData;
				models = options.models;
				searchAvailable = options.search_available === true;
				plans = savedPlansList;

				work = await teachingApi<TeachingWorkbench>('/teacher/teaching-workbenches', 'POST', {
					preparation_id: preparation.id,
					...(requestedTrialId ? { trial_id: requestedTrialId } : {})
				});
				input = structuredClone(work.payload);
				mode = deriveMode(input);

				groups = await teachingApi<TeachingComparisonGroup[]>(
					`/teacher/teaching-workbenches/${work.id}/comparisons`
				);

				if (groups.length) {
					const targetGroup = requestedTrialId
						? (groups.find((g) => g.trials.some((tItem) => tItem.id === requestedTrialId)) ??
							groups[0])
						: groups[0];
					chooseGroup(targetGroup);
					mode = deriveMode(targetGroup.payload);
					configOpen = false;
				} else if (requestedTrialId) {
					const existingTrial = await teachingApi<Trial>(
						`/teacher/teaching-trials/${requestedTrialId}`
					);
					const synth: TeachingComparisonGroup = {
						id: existingTrial.id,
						workbench_id: work.id,
						created_at: existingTrial.created_at ?? Math.floor(Date.now() / 1000),
						payload: {
							comparison_mode: 'models',
							title: existingTrial.config.title,
							description: existingTrial.config.description,
							candidates: [existingTrial.config.ai],
							sample: existingTrial.state.draft,
							sample_json: existingTrial.state.draft_json ?? null,
							sample_material_ids: existingTrial.state.material_ids ?? [],
							image_reading_enabled: existingTrial.state.image_reading_enabled ?? true
						},
						trials: [existingTrial]
					};
					chooseGroup(synth);
					mode = 'single';
					configOpen = false;
				} else {
					configOpen = mode !== 'single';
				}
				poll();
			} catch (e) {
				loadError = explainTrialError(e);
			} finally {
				loading = false;
			}
		})();

		window.visualViewport?.addEventListener('resize', updateDrawerMetrics);

		return () => {
			disposed = true;
			clearTimeout(timer);
			window.visualViewport?.removeEventListener('resize', updateDrawerMetrics);
		};
	});

	async function switchMode(nextMode: TrialMode) {
		if (nextMode === mode || busy || saving) return;
		const willDropExtra =
			(mode === 'prompts' &&
				input.candidates.length === 2 &&
				input.candidates[0].prompt !== input.candidates[1].prompt) ||
			(mode === 'models' && nextMode !== 'models' && input.candidates.length > 1);

		if (willDropExtra) {
			const ok = await confirmation.ask({
				title: $i18n.t('切换试教模式'),
				message: $i18n.t(
					'切换模式将以当前第一份配置为基础调整对比项，历史测试记录会完整保留，是否继续？'
				),
				confirmLabel: $i18n.t('确认切换')
			});
			if (!ok) return;
		}

		const first = structuredClone(input.candidates[0]);
		if (nextMode === 'prompts') {
			input = {
				...input,
				comparison_mode: 'prompts',
				candidates: [first, structuredClone(first)]
			};
			configOpen = true;
		} else if (nextMode === 'models') {
			const secondModel = models.find((m) => m.id !== first.model_id);
			const nextCandidates: AiCandidate[] =
				input.comparison_mode === 'models' && input.candidates.length > 1
					? input.candidates
					: secondModel
						? [first, { ...first, model_id: secondModel.id, thinking: 'model_default' }]
						: [first];
			input = {
				...input,
				comparison_mode: 'models',
				candidates: nextCandidates
			};
			configOpen = true;
		} else {
			input = {
				...input,
				comparison_mode: 'models',
				candidates: [first]
			};
			configOpen = false;
		}
		mode = nextMode;
		saved = false;
		runKey = null;
	}

	async function saveWorkbench(): Promise<TeachingWorkbench | null> {
		if (!work) return null;
		work = await teachingApi<TeachingWorkbench>(`/teacher/teaching-workbenches/${work.id}`, 'PUT', {
			expected_revision: work.revision,
			payload: input
		});
		saved = true;
		return work;
	}

	async function handleSaveOnly() {
		saving = true;
		error = '';
		try {
			await saveWorkbench();
			toast.success($i18n.t('试教配置已暂存'));
		} catch (e) {
			error = explainTrialError(e);
		} finally {
			saving = false;
		}
	}

	async function act(
		lane: TrialLane,
		actionName: string,
		text = '',
		retry = false,
		contentJson: WorkbenchInput['sample_json'] = undefined
	) {
		if (lane.busy) return;
		lane.busy = true;
		lane.error = '';
		lane.partial = '';
		touch();
		try {
			const laneChanged =
				input.sample !== lane.trial.state.draft ||
				(input.sample_json != null &&
					JSON.stringify(input.sample_json) !== JSON.stringify(lane.trial.state.draft_json ?? null));
			if (!retry && actionName === 'coaching_chat' && laneChanged) {
				await trialAction(
					lane.trial.id,
					{
						expected_sequence: lane.trial.sequence,
						idempotency_key: crypto.randomUUID(),
						action: 'save',
						text: input.sample,
						...(input.sample_json ? { content_json: input.sample_json } : {})
					},
					() => {}
				);
				await refreshLane(lane);
			}
			if (!retry) {
				lane.pending = {
					expected_sequence: lane.trial.sequence,
					idempotency_key: crypto.randomUUID(),
					action: actionName,
					text,
					...(contentJson ? { content_json: contentJson } : {})
				};
			}
			lane.controller = new AbortController();
			await trialAction(
				lane.trial.id,
				lane.pending,
				(delta) => {
					lane.partial += delta;
					touch();
				},
				lane.controller.signal
			);
			await refreshLane(lane);
			lane.pending = undefined;
			lane.partial = '';
			if (lane.trial.events.at(-1)?.call?.status === 'failed') {
				lane.error = '生成失败，输入和测试记录已保留。';
			}
		} catch (e) {
			lane.error = explainTrialError(e);
			await refreshLane(lane).catch(() => {});
		} finally {
			lane.busy = false;
			touch();
		}
	}

	async function runTrial(forceFresh = false) {
		if (!work || busy || saving) return;
		if (!sourceBranch) {
			const minRequired = draftMinChars > 0 ? draftMinChars : sampleHasImages ? 0 : 1;
			if (nonWhitespaceChars(input.sample) < minRequired || (nonWhitespaceChars(input.sample) === 0 && !sampleHasImages)) {
				error =
					nonWhitespaceChars(input.sample) === 0 && !sampleHasImages
						? $i18n.t('请先粘贴或导入一篇学生样稿，再开始试教。')
						: $i18n.t('当前样稿不足最低字数要求（至少 {{count}} 字）。', { count: minRequired });
				configOpen = false;
				if (isCompareLayout) showSampleModal = true;
				else mobileTab = 'sample';
				return;
			}
		}

		saving = true;
		error = '';
		const reuseIds = !forceFresh && !sourceBranch ? reusableTrialIds : [];
		try {
			if (!runKey) {
				await saveWorkbench();
				runKey = crypto.randomUUID();
			}
			const group = await teachingApi<TeachingComparisonGroup>(
				`/teacher/teaching-workbenches/${work.id}/comparisons`,
				'POST',
				{
					expected_revision: work.revision,
					idempotency_key: runKey,
					...(sourceBranch ?? {}),
					...(reuseIds.length ? { reuse_trial_ids: reuseIds } : {})
				}
			);
			runKey = null;
			sourceBranch = null;
			input = {
				...input,
				sample: group.trials[0].state.draft,
				sample_json: group.trials[0].state.draft_json ?? input.sample_json ?? null,
				sample_material_ids: group.trials[0].state.material_ids ?? input.sample_material_ids ?? []
			};
			groups = [group, ...groups.filter((g) => g.id !== group.id)];
			chooseGroup(group);
			configOpen = false;
			mobileTab = 'chat';
			const pendingLanes = lanes.filter((l) => l.trial.state.baseline === null);
			if (pendingLanes.length) {
				await Promise.all(
					pendingLanes.map((l) =>
						act(
							l,
							'confirm',
							group.payload.sample,
							false,
							group.payload.sample_json ?? undefined
						)
					)
				);
			}
		} catch (e) {
			error = explainTrialError(e);
		} finally {
			saving = false;
		}
	}

	async function handleStop(lane: TrialLane) {
		try {
			await refreshLane(lane);
			await trialAction(
				lane.trial.id,
				{
					expected_sequence: lane.trial.sequence,
					idempotency_key: crypto.randomUUID(),
					action: 'stop'
				},
				() => {}
			);
			lane.controller?.abort();
			await refreshLane(lane);
		} catch (e) {
			lane.error = explainTrialError(e);
			touch();
		}
	}

	async function handleRetry(lane: TrialLane) {
		if (lane.trial.events.at(-1)?.call?.status === 'failed') {
			await act(lane, 'retry');
		} else if (lane.pending) {
			await act(lane, lane.pending.action, lane.pending.text, true);
		}
	}

	function handleFold(lane: TrialLane) {
		collapsed = { ...collapsed, [lane.trial.id]: true };
		if (lanes[activeLaneIndex]?.trial.id === lane.trial.id) {
			activeLaneIndex = Math.max(
				0,
				lanes.findIndex((l) => !collapsed[l.trial.id])
			);
		}
	}

	function handleUnfold(lane: TrialLane) {
		collapsed = { ...collapsed, [lane.trial.id]: false };
		activeLaneIndex = lanes.indexOf(lane);
	}

	async function handleSend() {
		if (targetBusy || saving || dirty || !sendTargets.length) return;
		const outgoing = message.trim() || (sampleChanged ? PRESET_REVIEW_MESSAGE : '');
		if (!outgoing) return;
		const targets = [...sendTargets];
		const originalMessage = message;
		saving = true;
		error = '';
		try {
			await saveWorkbench();
		} catch (e) {
			error = explainTrialError(e);
			return;
		} finally {
			saving = false;
		}
		await Promise.all(targets.map((l) => act(l, 'coaching_chat', outgoing)));
		if (targets.every((l) => !l.error) && message === originalMessage) {
			message = '';
		}
	}

	async function handleRestoreCurrentConfig() {
		if (!current) return;
		const ok = await confirmation.ask({
			title: $i18n.t('还原为本轮测试配置'),
			message: $i18n.t('将放弃尚未测试的配置修改，恢复为当前反馈实际使用的设置，是否继续？'),
			confirmLabel: $i18n.t('确认还原')
		});
		if (!ok) return;
		input = {
			...structuredClone(current.payload),
			sample: lanes[0]?.trial.state.draft ?? input.sample,
			sample_json: lanes[0]?.trial.state.draft_json ?? input.sample_json ?? null,
			sample_material_ids: lanes[0]?.trial.state.material_ids ?? input.sample_material_ids ?? []
		};
		mode = deriveMode(input);
		saved = false;
		runKey = null;
	}

	function openSavePlan(lane: TrialLane) {
		savePlanTarget = lane;
		savePlanName = `${lane.trial.config.title} · ${laneTitle(lane)}`;
		savePlanError = '';
		showSavePlanModal = true;
	}

	async function confirmSavePlan() {
		if (!savePlanTarget || !savePlanName.trim()) return;
		savingPlan = true;
		savePlanError = '';
		try {
			const plan = await teachingApi<SavedTeachingPlan>('/teacher/saved-teaching-plans', 'POST', {
				trial_id: savePlanTarget.trial.id,
				name: savePlanName.trim()
			});
			plans = [plan, ...plans.filter((p) => p.id !== plan.id)];
			showSavePlanModal = false;
			toast.success($i18n.t('已收藏到常用方案库'));
		} catch (e) {
			savePlanError = explainTrialError(e);
		} finally {
			savingPlan = false;
		}
	}

	function openAdoptFromLane(lane: TrialLane) {
		adoptSource = { kind: 'trial', lane };
		adoptIncludeTask = !preparation?.assignment_id;
		adoptKey = null;
		adoptError = '';
		showAdoptModal = true;
	}

	function openAdoptFromPlan(plan: SavedTeachingPlan) {
		showPlansModal = false;
		adoptSource = { kind: 'plan', plan };
		adoptIncludeTask = !preparation?.assignment_id;
		adoptKey = null;
		adoptError = '';
		showAdoptModal = true;
	}

	async function confirmAdopt() {
		if (!adoptSource || !preparation) return;
		adoptingBusy = true;
		adoptError = '';
		adoptKey ??= crypto.randomUUID();
		try {
			const includeTask = !preparation.assignment_id && adoptIncludeTask;
			if (adoptSource.kind === 'trial') {
				await teachingApi(`/teacher/teaching-preparations/${preparation.id}/adopt`, 'POST', {
					expected_revision: preparation.revision,
					trial_id: adoptSource.lane.trial.id,
					include_task: includeTask,
					idempotency_key: adoptKey
				});
			} else {
				await teachingApi(
					`/teacher/saved-teaching-plans/${adoptSource.plan.id}/adopt/${preparation.id}`,
					'POST',
					{
						expected_revision: preparation.revision,
						include_task: includeTask,
						idempotency_key: adoptKey
					}
				);
			}
			toast.success($i18n.t('已将所选配置带回作业设置'));
			await goto(returnUrl);
		} catch (e) {
			adoptError = explainTrialError(e);
		} finally {
			adoptingBusy = false;
		}
	}

	async function handleLoadPlan(plan: SavedTeachingPlan) {
		if (unsaved) {
			const ok = await confirmation.ask({
				title: $i18n.t('替换当前试教配置？'),
				message: $i18n.t('载入该方案将替换当前编辑中的提示词与模型，历史测试记录会保留。'),
				confirmLabel: $i18n.t('确认替换')
			});
			if (!ok) return;
		}
		input = {
			...input,
			comparison_mode: 'models',
			title: preparation?.assignment_id ? input.title : plan.config.title,
			description: preparation?.assignment_id ? input.description : plan.config.description,
			candidates: [structuredClone(plan.config.ai)]
		};
		mode = 'single';
		saved = false;
		runKey = null;
		showPlansModal = false;
		configOpen = true;
		toast.success($i18n.t('已载入方案「{{name}}」', { name: plan.name }));
	}

	async function handleRenamePlan(event: CustomEvent<{ plan: SavedTeachingPlan; name: string }>) {
		const { plan, name } = event.detail;
		try {
			const updated = await teachingApi<SavedTeachingPlan>(
				`/teacher/saved-teaching-plans/${plan.id}`,
				'PATCH',
				{ name }
			);
			plans = plans.map((p) => (p.id === updated.id ? updated : p));
			toast.success($i18n.t('方案名称已更新'));
		} catch (e) {
			toast.error(explainTrialError(e));
		}
	}

	async function handleRemovePlan(event: CustomEvent<SavedTeachingPlan>) {
		const plan = event.detail;
		const ok = await confirmation.ask({
			title: $i18n.t('删除常用方案？'),
			message: $i18n.t('删除「{{name}}」后无法恢复，不会影响已发布作业与历史试教记录。', {
				name: plan.name
			}),
			confirmLabel: $i18n.t('Delete'),
			variant: 'danger'
		});
		if (!ok) return;
		try {
			await teachingApi(`/teacher/saved-teaching-plans/${plan.id}`, 'DELETE');
			plans = plans.filter((p) => p.id !== plan.id);
			toast.success($i18n.t('方案已删除'));
		} catch (e) {
			toast.error(explainTrialError(e));
		}
	}

	async function handleBackToAssignment() {
		if (differsFromPreparation) {
			const ok = await confirmation.ask({
				title: $i18n.t('尚未将试教配置应用到作业'),
				message: $i18n.t(
					'你在试教中修改了提示词或模型，直接返回不会更新作业草稿。如需生效，请点击结果区的「应用到本作业」。确认直接返回吗？'
				),
				confirmLabel: $i18n.t('直接返回')
			});
			if (!ok) return;
		}
		await goto(returnUrl);
	}
</script>

<svelte:window
	on:resize={updateDrawerMetrics}
	on:keydown={(e) => {
		if (e.key === 'Escape' && configOpen && !hasAnyModalOpen) {
			configOpen = false;
		}
	}}
/>

<TeacherPageShell
	width="full"
	crumbs={[{ label: $i18n.t('Assignments'), href: '/teacher/assignments' }]}
	title={input.title || $i18n.t('教师试教工作台')}
>
	<svelte:fragment slot="nav-actions">
		{#if !loading && !loadError && work && preparation}
			<EduBadge tone="amber" soft>{$i18n.t('试教 · 学生不可见')}</EduBadge>
			<button type="button" class={RW_BTN_SECONDARY} on:click={handleBackToAssignment}>
				← {$i18n.t('返回作业设置')}
			</button>
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				on:click={() => {
					configOpen = false;
					showHistoryModal = true;
				}}
			>
				{$i18n.t('测试记录')} ({groups.length})
			</button>
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				on:click={() => {
					configOpen = false;
					showPlansModal = true;
				}}
			>
				{$i18n.t('方案库')} ({plans.length})
			</button>
		{/if}
	</svelte:fragment>

	<div class="relative flex min-h-[calc(100vh-116px)] flex-col {RW_CANVAS_BG}">
		{#if loading}
			<div class="flex flex-1 items-center justify-center p-10 text-sm text-gray-500" role="status">
				{$i18n.t('正在载入试教工作台…')}
			</div>
		{:else if loadError || !work || !preparation}
			<div
				class="mx-auto my-10 max-w-xl space-y-4 rounded-xl border border-red-200 bg-white p-6 text-center dark:border-red-900/60 dark:bg-gray-900"
			>
				<p role="alert" class="text-sm text-red-600 dark:text-red-400">
					{loadError || $i18n.t('无法加载试教工作台')}
				</p>
				<EduButton on:click={() => goto('/teacher/assignments')}>
					{$i18n.t('返回作业列表')}
				</EduButton>
			</div>
		{:else}
			{#if configOpen}
				<div
					role="presentation"
					class="absolute inset-0 z-20 bg-[#15314E]/22 backdrop-blur-[1px] dark:bg-black/50"
					on:click={() => (configOpen = false)}
				></div>
			{/if}

			<!-- 唯一吸顶工作台控制与配置拉手栏（与下方抽屉无缝贴合） -->
			<header
				use:observeHeader
				class="sticky top-0 {drawerFullScreen
					? 'z-40'
					: 'z-30'} border-b border-[#DCE2E9] dark:border-gray-800"
			>
				<div class="bg-white/95 backdrop-blur dark:bg-gray-900/95">
					<div
						class="mx-auto flex max-w-screen-2xl flex-wrap items-center justify-between gap-2.5 px-4 py-2 sm:px-6"
					>
						<!-- 左侧三态模式切换 -->
						<div
							role="tablist"
							aria-label={$i18n.t('试教模式')}
							class="inline-flex rounded-lg border border-[#DCE2E9] bg-[#F5F7FA] p-0.5 text-xs font-medium dark:border-gray-700 dark:bg-gray-850"
						>
							{#each [{ id: 'single', label: '单方案试教' }, { id: 'models', label: '多模型对比' }, { id: 'prompts', label: '提示词 A/B' }] as tab}
								{@const active = mode === tab.id}
								<button
									type="button"
									role="tab"
									aria-selected={active}
									disabled={busy || saving}
									on:click={() => switchMode(tab.id as TrialMode)}
									class="rounded-md px-3 py-1 transition disabled:opacity-50 {active
										? 'bg-[#20406A] text-white shadow-2xs dark:bg-sky-500 dark:text-gray-950'
										: 'text-[#647084] hover:text-[#253448] dark:text-gray-300 dark:hover:text-white'}"
								>
									{$i18n.t(tab.label)}
								</button>
							{/each}
						</div>

						<!-- 中部融合配置触发器（直接对应下方抽屉） -->
						<div
							class="flex min-w-0 flex-1 flex-wrap items-center justify-center gap-2 sm:justify-start"
						>
							<button
								type="button"
								aria-expanded={configOpen}
								aria-controls="trial-config-drawer"
								on:click={() => (configOpen = !configOpen)}
								class="inline-flex min-w-0 max-w-full items-center gap-2 rounded-lg border px-3 py-1.5 text-xs transition {configOpen
									? 'border-[#20406A] bg-[#20406A]/8 text-[#20406A] dark:border-sky-400 dark:bg-sky-500/15 dark:text-sky-200'
									: dirty
										? 'border-amber-300 bg-amber-50/70 text-[#253448] hover:border-amber-400 dark:border-amber-800 dark:bg-amber-950/30 dark:text-gray-100'
										: 'border-[#DCE2E9] bg-[#FAFBFD] text-[#253448] hover:border-[#20406A]/50 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-200'}"
							>
								<span
									class="h-1.5 w-1.5 shrink-0 rounded-full {dirty
										? 'bg-[#FF6A45]'
										: unsaved
											? 'bg-amber-500'
											: 'bg-[#20406A]/45 dark:bg-sky-400/60'}"
								></span>
								<span class="flex min-w-0 items-center gap-1.5 overflow-hidden">
									{#if mode === 'models' && input.candidates.length > 1}
										<span class="shrink-0 font-medium sm:hidden">
											{$i18n.t('对比模型')} ({input.candidates.length})
										</span>
										<span
											class="hidden min-w-0 truncate font-medium sm:inline"
											title={configSummaryText}
										>
											{configSummaryText}
										</span>
									{:else}
										<span class="min-w-0 truncate font-medium" title={configSummaryText}>
											{configSummaryText}
										</span>
									{/if}
									<span class="shrink-0 text-[#647084] dark:text-gray-400">
										· {$i18n.t('提示词')}
										{promptCharCount}
										{$i18n.t('字')}
									</span>
								</span>
								<span
									class="ml-1 inline-flex shrink-0 items-center gap-1 font-medium text-[#20406A] dark:text-sky-300"
								>
									{$i18n.t('调整配置')}
									<DisclosureChevron open={configOpen} />
								</span>
							</button>

							{#if dirty}
								<EduBadge tone="amber" soft>{$i18n.t('配置已修改')}</EduBadge>
								<button
									type="button"
									class={RW_BTN_SECONDARY}
									disabled={busy}
									on:click={handleRestoreCurrentConfig}
								>
									{$i18n.t('还原配置')}
								</button>
							{/if}
						</div>

						<!-- 右侧唯一收起态运行按钮（抽屉打开时隐藏，避免主按钮重复） -->
						{#if !configOpen}
							<div class="flex shrink-0 items-center gap-2">
								{#if dirty}
									<button
										type="button"
										disabled={busy || saving}
										on:click={() => runTrial()}
										class={RW_BTN_PRIMARY_SM}
									>
										{headerDirtyRunLabel}
									</button>
								{:else if sourceBranch}
									<button
										type="button"
										disabled={busy || saving}
										on:click={() => runTrial()}
										class={RW_BTN_PRIMARY_SM}
									>
										{$i18n.t('从此节点开始测试')}
									</button>
								{:else if isCompareLayout && !hasStarted}
									<button
										type="button"
										disabled={busy || saving}
										on:click={() => runTrial()}
										class={RW_BTN_PRIMARY_SM}
									>
										{$i18n.t('开始并行测试')}
									</button>
								{:else if hasStarted}
									<button
										type="button"
										class={RW_BTN_SECONDARY}
										disabled={busy || saving}
										on:click={() => runTrial(true)}
									>
										{$i18n.t('重新初读')}
									</button>
								{/if}
							</div>
						{/if}
					</div>
				</div>

				{#if sourceBranch || error}
					<div
						class="border-t border-[#ECEFF3] bg-[#FAFBFD] px-4 py-2 sm:px-6 dark:border-gray-800 dark:bg-gray-900"
					>
						<div class="mx-auto max-w-screen-2xl space-y-2">
							{#if sourceBranch}
								<div
									class="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sky-200 bg-sky-50/70 px-3 py-1.5 text-xs text-sky-900 dark:border-sky-900/50 dark:bg-sky-950/30 dark:text-sky-200"
								>
									<span>
										{$i18n.t(
											'已选中分叉起点：新一轮测试将继承该节点之前的样稿与对话历史，并应用你调整后的配置。'
										)}
									</span>
									<div class="flex items-center gap-2">
										<button
											type="button"
											class={RW_BTN_SECONDARY}
											on:click={() => (sourceBranch = null)}
										>
											{$i18n.t('取消分叉')}
										</button>
										{#if !configOpen}
											<button
												type="button"
												disabled={busy || saving}
												on:click={() => runTrial()}
												class={RW_BTN_PRIMARY_SM}
											>
												{$i18n.t('从此节点开始测试')}
											</button>
										{/if}
									</div>
								</div>
							{/if}

							{#if error}
								<div
									role="alert"
									class="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
								>
									{error}
								</div>
							{/if}
						</div>
					</div>
				{/if}

				<!-- 锚定式浮层配置抽屉（无缝贴合配置栏下方展开；窄屏/剩余空间不足时全屏贴合） -->
				{#if configOpen}
					<section
						id="trial-config-drawer"
						aria-label={$i18n.t('AI 辅导配置')}
						class={drawerFullScreen
							? 'fixed inset-x-0 top-0 z-40 flex h-[100dvh] flex-col overflow-hidden bg-[#F7F3EA] dark:bg-gray-900'
							: `absolute inset-x-0 top-full z-30 flex flex-col overflow-hidden border-b border-[#DCE2E9] bg-[#F7F3EA] shadow-[0_20px_50px_rgba(21,49,78,0.16)] dark:border-gray-700 dark:bg-gray-900 ${
									drawerMaxHeightPx === null ? 'max-h-[calc(100dvh-11rem)]' : ''
								}`}
						style={drawerFullScreen
							? drawerViewportHeightPx !== null
								? `height: ${drawerViewportHeightPx}px;`
								: undefined
							: drawerMaxHeightPx !== null
								? `max-height: ${drawerMaxHeightPx}px;`
								: undefined}
					>
						{#if drawerFullScreen}
							<div
								class="flex shrink-0 items-center justify-between border-b border-[#DCE2E9] bg-white px-4 py-2.5 dark:border-gray-800 dark:bg-gray-900"
							>
								<span class="text-sm font-semibold text-[#253448] dark:text-gray-100">
									{$i18n.t('AI 辅导配置')}
								</span>
								<button
									type="button"
									aria-label={$i18n.t('Close')}
									on:click={() => (configOpen = false)}
									class="rounded-lg p-1.5 text-gray-500 transition hover:bg-gray-100 hover:text-gray-800 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-200"
								>
									<XMark className="size-4" />
								</button>
							</div>
						{/if}
						<TrialConfigPanel
							bind:input
							{mode}
							{models}
							{searchAvailable}
							{busy}
							{saving}
							{unsaved}
							{saved}
							isExistingAssignment={Boolean(preparation.assignment_id)}
							showCollapse={true}
							runLabel={drawerRunLabel}
							{reuseNotice}
							on:change={() => {
								saved = false;
								runKey = null;
							}}
							on:saveOnly={handleSaveOnly}
							on:run={() => runTrial()}
							on:close={() => (configOpen = false)}
						/>
					</section>
				{/if}
			</header>

			<!-- 主工作区：单方案镜像左右分栏 vs 多模型/A-B 全宽对比 -->
			{#if !isCompareLayout}
				<!-- 窄屏切换 Tab（单方案模式） -->
				<div
					class="flex border-b border-[#DCE2E9] bg-white px-4 py-2 lg:hidden dark:border-gray-800 dark:bg-gray-900"
				>
					<div
						class="inline-flex w-full rounded-lg bg-[#F5F7FA] p-0.5 text-xs font-medium dark:bg-gray-850"
					>
						<button
							type="button"
							on:click={() => (mobileTab = 'chat')}
							class="flex-1 rounded-md py-1.5 transition {mobileTab === 'chat'
								? 'bg-white text-[#20406A] shadow-2xs dark:bg-gray-700 dark:text-white'
								: 'text-gray-500'}"
						>
							{$i18n.t('AI 反馈与对话')}
						</button>
						<button
							type="button"
							on:click={() => (mobileTab = 'sample')}
							class="flex-1 rounded-md py-1.5 transition {mobileTab === 'sample'
								? 'bg-white text-[#20406A] shadow-2xs dark:bg-gray-700 dark:text-white'
								: 'text-gray-500'}"
						>
							{$i18n.t('学生样稿')} ({nonWhitespaceChars(input.sample)})
						</button>
					</div>
				</div>

				<!-- 桌面左右分栏（镜像真实学生工作区：左 AI 对话 + 右模拟学生样稿） -->
				<div
					class="mx-auto grid w-full max-w-screen-2xl flex-1 min-h-0 grid-cols-1 lg:grid-cols-12"
				>
					<!-- 左栏：AI 对话与模拟学生输入 -->
					<div
						class="flex min-h-[520px] flex-col border-[#DCE2E9] bg-white lg:col-span-7 lg:border-r dark:border-gray-800 dark:bg-gray-950 {mobileTab ===
						'chat'
							? ''
							: 'hidden lg:flex'}"
					>
						{#if lanes[0]}
							<div class="min-h-0 flex-1">
								<TrialLaneCard
									embedded
									lane={lanes[0]}
									title={laneTitle(lanes[0])}
									model={findModel(lanes[0].trial.config.ai.model_id)}
									{searchAvailable}
									isSavedPlan={plans.some((p) => p.trial_id === lanes[0].trial.id)}
									published={Boolean(preparation.published)}
									globalBusy={busy}
									on:adopt={(e) => openAdoptFromLane(e.detail)}
									on:savePlan={(e) => openSavePlan(e.detail)}
									on:stop={(e) => handleStop(e.detail)}
									on:retry={(e) => handleRetry(e.detail)}
									on:branch={(e) => {
										sourceBranch = {
											source_trial_id: e.detail.trialId,
											source_sequence: e.detail.sequence
										};
										configOpen = true;
									}}
								/>
							</div>
						{:else}
							<div class="flex flex-1 flex-col items-center justify-center px-8 py-16 text-center">
								<div
									class="mb-4 flex h-11 w-11 items-center justify-center rounded-xl bg-[#F7F3EA] text-lg text-[#20406A] dark:bg-gray-800 dark:text-sky-300"
								>
									✦
								</div>
								<h2 class="text-base font-semibold text-[#253448] dark:text-gray-100">
									{$i18n.t('以真实学生视角预演 AI 辅导')}
								</h2>
								<p class="mt-2 max-w-md text-sm leading-relaxed text-[#647084] dark:text-gray-400">
									{$i18n.t(
										'在右侧粘贴或导入一篇学生初稿，点击「确认样稿并开始 AI 初读」。完成后，你可以模拟学生追问、修改样稿测试复看，满意后一键应用到本作业。'
									)}
								</p>
							</div>
						{/if}

						<TrialComposer
							bind:message
							bind:recipient
							{lanes}
							{laneTitle}
							comparisonMode={current?.payload.comparison_mode ?? input.comparison_mode}
							{sampleChanged}
							{dirty}
							{targetBusy}
							{saving}
							hasTargets={sendTargets.length > 0}
							on:send={handleSend}
						/>
					</div>

					<!-- 右栏：模拟学生样稿编辑区 -->
					<div
						class="min-h-[460px] lg:col-span-5 {mobileTab === 'sample' ? '' : 'hidden lg:block'}"
					>
						<TrialSampleEditor
							workbenchId={work?.id ?? ''}
							bind:sample={input.sample}
							bind:sampleJson={input.sample_json}
							bind:sampleMaterialIds={input.sample_material_ids}
							baseline={activeBaseline}
							baselineJson={activeBaselineJson}
							imageReadingEnabled={input.image_reading_enabled !== false}
							{models}
							candidates={input.candidates}
							{draftMinChars}
							started={hasStarted}
							{busy}
							{saving}
							hasSourceBranch={Boolean(sourceBranch)}
							on:start={() => runTrial()}
							on:restoreBaseline={() => {
								if (activeBaseline !== null) {
									input = {
										...input,
										sample: activeBaseline,
										sample_json: structuredClone(activeBaselineJson)
									};
								}
							}}
						/>
					</div>
				</div>
			{:else}
				<!-- 多模型对比 / 提示词 A/B 全宽布局 -->
				<div class="mx-auto flex w-full max-w-screen-2xl flex-1 flex-col gap-4 p-4 sm:p-5">
					<!-- 共享样稿状态条（只管样稿，不再放重复的「开始并行测试」按钮） -->
					<div
						class="{RW_PAPER_SHEET} flex flex-wrap items-center justify-between gap-3 px-4 py-2.5"
					>
						<div class="flex min-w-0 flex-wrap items-center gap-2 text-xs">
							<span class="font-semibold text-[#253448] dark:text-gray-100">
								{$i18n.t('共享试教样稿')}
							</span>
							<EduBadge
								tone={nonWhitespaceChars(input.sample) >=
								(draftMinChars > 0 ? draftMinChars : sampleHasImages ? 0 : 1)
									? 'emerald'
									: 'amber'}
								soft
							>
								{nonWhitespaceChars(input.sample)}
								{$i18n.t('字')}
							</EduBadge>
							{#if input.sample.trim() || sampleHasImages}
								<span class="max-w-lg truncate text-gray-500 dark:text-gray-400">
									{input.sample.trim().slice(0, 90) || $i18n.t('已导入含图样稿')}
								</span>
							{:else}
								<span class="text-amber-700 dark:text-amber-400">
									{$i18n.t('尚未填入样稿，请先点击右侧按钮粘贴或导入学生初稿。')}
								</span>
							{/if}
						</div>

						<button
							type="button"
							class={RW_BTN_SECONDARY}
							on:click={() => (showSampleModal = true)}
						>
							{$i18n.t(input.sample.trim() || sampleHasImages ? '查看 / 修改样稿' : '粘贴或导入样稿')}
						</button>
					</div>

					<!-- 已收起的对比列恢复胶囊 -->
					{#if lanes.some((l) => collapsed[l.trial.id])}
						<div class="flex flex-wrap items-center gap-2" aria-label={$i18n.t('已收起的对比列')}>
							{#each lanes.filter((l) => collapsed[l.trial.id]) as lane}
								{@const st = teachingTrialStatus(lane.trial)}
								<button
									type="button"
									aria-expanded="false"
									aria-label={`${$i18n.t('展开')} ${laneTitle(lane)}`}
									on:click={() => handleUnfold(lane)}
									class={RW_BTN_SECONDARY}
								>
									<span>{$i18n.t('展开')} {laneTitle(lane)}</span>
									{#if lane.busy || lane.trial.state.running_event_id}
										<span class="text-sky-600">· {$i18n.t('正在生成…')}</span>
									{:else if st.status === 'failed'}
										<span class="text-red-600">· {$i18n.t('生成失败')}</span>
									{:else if st.status === 'ready'}
										<span class="text-emerald-600">· {$i18n.t('已完成')}</span>
									{/if}
									<DisclosureChevron open={false} />
								</button>
							{/each}
						</div>
					{/if}

					<!-- 窄屏对比列切换胶囊 -->
					{#if expanded.length > 1}
						<div class="flex flex-wrap gap-2 lg:hidden">
							{#each expanded as lane}
								{@const idx = lanes.indexOf(lane)}
								<button
									type="button"
									on:click={() => (activeLaneIndex = idx)}
									class="rounded-lg border px-3 py-1 text-xs font-medium transition {idx ===
									activeLaneIndex
										? 'border-[#20406A] bg-[#20406A] text-white'
										: 'border-[#CFD7E2] bg-white text-gray-700 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-300'}"
								>
									{laneTitle(lane)}
								</button>
							{/each}
						</div>
					{/if}

					<!-- 全宽并行泳道 -->
					{#if expanded.length}
						<div
							class="grid min-w-0 items-start gap-4 {expanded.length === 3
								? 'lg:grid-cols-3'
								: expanded.length === 2
									? 'lg:grid-cols-2'
									: 'grid-cols-1'}"
						>
							{#each expanded as lane (lane.trial.id)}
								<div class={lanes.indexOf(lane) === activeLaneIndex ? '' : 'hidden lg:block'}>
									<TrialLaneCard
										{lane}
										title={laneTitle(lane)}
										model={findModel(lane.trial.config.ai.model_id)}
										{searchAvailable}
										isSavedPlan={plans.some((p) => p.trial_id === lane.trial.id)}
										published={Boolean(preparation.published)}
										globalBusy={busy}
										foldable={lanes.length > 1}
										on:fold={(e) => handleFold(e.detail)}
										on:adopt={(e) => openAdoptFromLane(e.detail)}
										on:savePlan={(e) => openSavePlan(e.detail)}
										on:stop={(e) => handleStop(e.detail)}
										on:retry={(e) => handleRetry(e.detail)}
										on:branch={(e) => {
											sourceBranch = {
												source_trial_id: e.detail.trialId,
												source_sequence: e.detail.sequence
											};
											configOpen = true;
										}}
									/>
								</div>
							{/each}
						</div>
					{:else}
						<div
							class="flex flex-1 flex-col items-center justify-center rounded-xl border border-dashed border-[#CFD7E2] bg-white/80 px-6 py-14 text-center dark:border-gray-800 dark:bg-gray-900/50"
						>
							<p class="text-sm font-semibold text-[#253448] dark:text-gray-200">
								{$i18n.t(mode === 'prompts' ? '提示词 A/B 对比已就绪' : '多模型横向对比已就绪')}
							</p>
							<p class="mt-1.5 max-w-md text-xs leading-relaxed text-[#647084] dark:text-gray-400">
								{$i18n.t(
									'在上方确认好对比项与共享学生样稿，点击「开始并行测试」即可同时观察各列流式反馈。'
								)}
							</p>
							<div class="mt-4 flex flex-wrap items-center justify-center gap-2">
								<button type="button" class={RW_BTN_SECONDARY} on:click={() => (configOpen = true)}>
									{$i18n.t('调整配置')}
								</button>
								<button
									type="button"
									class={RW_BTN_SECONDARY}
									on:click={() => (showSampleModal = true)}
								>
									{$i18n.t(input.sample.trim() || sampleHasImages ? '查看 / 修改样稿' : '粘贴或导入样稿')}
								</button>
							</div>
						</div>
					{/if}

					<!-- 对比模式统一模拟学生发送栏 -->
					<div class="overflow-hidden {RW_PAPER_SHEET}">
						<TrialComposer
							bind:message
							bind:recipient
							{lanes}
							{laneTitle}
							comparisonMode={current?.payload.comparison_mode ?? input.comparison_mode}
							showRecipientPicker={true}
							showSampleButton={true}
							{sampleChanged}
							{dirty}
							{targetBusy}
							{saving}
							hasTargets={sendTargets.length > 0}
							on:send={handleSend}
							on:openSample={() => (showSampleModal = true)}
						/>
					</div>
				</div>
			{/if}
		{/if}
	</div>
</TeacherPageShell>

<!-- 对比模式共享样稿弹窗 -->
<Modal bind:show={showSampleModal} size="xl" title={$i18n.t('共享试教样稿')} bodyClassName="!p-0">
	<div class="h-[68vh] min-h-[380px]">
		<TrialSampleEditor
			workbenchId={work?.id ?? ''}
			bind:sample={input.sample}
			bind:sampleJson={input.sample_json}
			bind:sampleMaterialIds={input.sample_material_ids}
			baseline={activeBaseline}
			baselineJson={activeBaselineJson}
			imageReadingEnabled={input.image_reading_enabled !== false}
			{models}
			candidates={input.candidates}
			{draftMinChars}
			started={hasStarted}
			{busy}
			{saving}
			hasSourceBranch={Boolean(sourceBranch)}
			startLabel={$i18n.t('确认样稿并开始并行测试')}
			on:start={() => {
				showSampleModal = false;
				void runTrial();
			}}
			on:restoreBaseline={() => {
				if (activeBaseline !== null) {
					input = {
						...input,
						sample: activeBaseline,
						sample_json: structuredClone(activeBaselineJson)
					};
				}
			}}
		/>
	</div>
</Modal>

<!-- 测试历史弹窗 -->
<TrialHistoryDrawer
	bind:show={showHistoryModal}
	{groups}
	currentGroupId={current?.id ?? null}
	{models}
	{busy}
	on:select={(e) => {
		chooseGroup(e.detail);
		mode = deriveMode(e.detail.payload);
	}}
/>

<!-- 常用方案库弹窗 -->
<SavedPlansDrawer
	bind:show={showPlansModal}
	{plans}
	{models}
	{searchAvailable}
	published={Boolean(preparation?.published)}
	{busy}
	on:load={(e) => handleLoadPlan(e.detail)}
	on:adopt={(e) => openAdoptFromPlan(e.detail)}
	on:rename={handleRenamePlan}
	on:remove={handleRemovePlan}
/>

<!-- 收藏方案弹窗 -->
<Modal
	bind:show={showSavePlanModal}
	size="sm"
	title={$i18n.t('收藏到常用方案库')}
	busy={savingPlan}
>
	{#if savePlanTarget}
		<p class="my-2 text-xs leading-relaxed text-gray-500 dark:text-gray-400">
			{laneTitle(savePlanTarget)} — {$i18n.t(
				'将本次反馈实际使用的提示词和模型存入你的个人方案库，方便后续其他作业复用。'
			)}
		</p>
		{#if dirty}
			<p
				class="mb-3 rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
			>
				{$i18n.t('当前修改尚未测试，收藏的是本次反馈实际使用的配置。')}
			</p>
		{/if}
		{#if savePlanError}
			<p role="alert" class="mb-2 text-sm text-red-600">{$i18n.t(savePlanError)}</p>
		{/if}
		<label class="grid gap-1.5 text-sm">
			<span>{$i18n.t('方案名称')}</span>
			<input class={EDU_FIELD_CLASS} bind:value={savePlanName} />
		</label>
	{/if}
	<svelte:fragment slot="footer">
		<button
			class="rw-dialog-button"
			disabled={savingPlan}
			on:click={() => (showSavePlanModal = false)}
		>
			{$i18n.t('Cancel')}
		</button>
		<button
			class="rw-dialog-button rw-dialog-button-primary"
			disabled={savingPlan || !savePlanTarget || !savePlanName.trim()}
			on:click={confirmSavePlan}
		>
			{$i18n.t('确认收藏')}
		</button>
	</svelte:fragment>
</Modal>

<!-- 一步应用到本作业确认弹窗 -->
{#if preparation}
	<AdoptConfigModal
		bind:show={showAdoptModal}
		{preparation}
		targetConfig={adoptSource
			? adoptSource.kind === 'trial'
				? adoptSource.lane.trial.config
				: adoptSource.plan.config
			: null}
		targetTitle={adoptSource
			? adoptSource.kind === 'trial'
				? laneTitle(adoptSource.lane)
				: adoptSource.plan.name
			: ''}
		{models}
		{searchAvailable}
		bind:includeTask={adoptIncludeTask}
		busy={adoptingBusy}
		error={adoptError}
		on:confirm={confirmAdopt}
	/>
{/if}

<ConfirmDialog bind:this={confirmation} />
