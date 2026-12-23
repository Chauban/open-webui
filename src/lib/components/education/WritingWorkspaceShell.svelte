<script lang="ts">
	import Modal from '$lib/components/common/Modal.svelte';
	import DisclosureChevron from '$lib/components/common/DisclosureChevron.svelte';
	import { disclosureSlide } from '$lib/utils/disclosure';
	import { pollReadingProgress } from './reading-progress';
	import { createReadingWatchdog } from './reading-watchdog';
	import { teachingApi } from '$lib/apis/education/teaching';
	import { workspaceBackground } from '$lib/utils/workspace-background';
	let teachingSummary = null;
	async function refreshTeachingSummary() {
		if (assignment?.task_mode !== 'revise_argument' || !writingSession?.id) return;
		const sessionId = writingSession.id;
		const generation = loadGeneration;
		const next = await teachingApi<any>(`/writing-sessions/${writingSession.id}/teaching-summary`);
		if (!disposed && generation === loadGeneration && sessionId === writingSession.id)
			teachingSummary = next;
	}
	import {
		reflectionAnswerSignature,
		retainApplicableReflectionDrafts
	} from '$lib/utils/reflection-questions';
	import { isRevision } from '$lib/utils/task-types';
	import {
		createConversationSection,
		createDiscussionLedgerItem,
		type DiscussionLedgerItem,
		getRevisionReadings,
		requestRevisionReading,
		type ConversationSection,
		type RevisionReading,
		type ReadingPurpose
	} from '$lib/apis/education';
	import ConversationSections from '$lib/components/education/ConversationSections.svelte';
	import DiscussionLedger from '$lib/components/education/DiscussionLedger.svelte';
	import WritingAnchorBar from '$lib/components/education/WritingAnchorBar.svelte';
	import { highlightQuote } from './writing-document-extensions';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import type { WritingVersionTrigger } from '$lib/apis/education/types';
	import { getContext, onDestroy, onMount, tick } from 'svelte';
	import { get } from 'svelte/store';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { toast } from 'svelte-sonner';
	import { config, models, selectedFolder, user } from '$lib/stores';

	import WritingEditor from './WritingEditor.svelte';
	import WritingSaveNotice from './WritingSaveNotice.svelte';
	import {
		createWritingBackup,
		downloadWritingBackup,
		type WritingBackup
	} from '$lib/utils/writing-backup';
	import {
		writingSaveProblem,
		waitForWritingSave,
		type WritingSaveProblem
	} from '$lib/utils/writing-save';
	import WordDownloadButton from './WordDownloadButton.svelte';
	import { textDocument, hasDocumentContent, documentText } from '$lib/utils/writing-document';
	import Spinner from '$lib/components/common/Spinner.svelte';
	import Chat from '$lib/components/chat/Chat.svelte';
	import ReviewResultCard from '$lib/components/education/ReviewResultCard.svelte';
	import WritingComposition from '$lib/components/education/WritingComposition.svelte';
	import SubmissionHistoryModal from '$lib/components/education/SubmissionHistoryModal.svelte';
	import AssignmentBrief from '$lib/components/education/AssignmentBrief.svelte';
	import EduDataNotice from '$lib/components/education/EduDataNotice.svelte';
	import ChallengeDialog from '$lib/components/education/ChallengeDialog.svelte';
	import ChallengeChecklist from '$lib/components/education/ChallengeChecklist.svelte';
	import EduButton from '$lib/components/education/EduButton.svelte';
	import EduStateCard from '$lib/components/education/EduStateCard.svelte';
	import ReflectionAnswerForm from '$lib/components/education/ReflectionAnswerForm.svelte';
	import ReadingLock from '$lib/components/education/ReadingLock.svelte';
	import WritingMaterials from './WritingMaterials.svelte';
	import { attachWritingMaterials } from '$lib/apis/education';
	import { selectMaterial } from '$lib/types/writing-materials';
	import DraftBaselineStep from '$lib/components/education/DraftBaselineStep.svelte';
	import EditorImportDialog from '$lib/components/education/EditorImportDialog.svelte';
	import WritingReferenceCheck from '$lib/components/education/WritingReferenceCheck.svelte';
	import { IMAGE_ACCEPT } from '$lib/utils/text-import';
	import ThinkingSwitch from '$lib/components/education/ThinkingSwitch.svelte';
	import ConfirmDialog from '$lib/components/common/ConfirmDialog.svelte';
	import { refreshChatList, refreshFolderChatLists } from '$lib/stores/chatList';
	import { prepareAssistantContentForWriting } from '$lib/utils/writing-content';
	import type { ImportInfo } from '$lib/utils/text-import';
	import { createSerializedSaveRunner } from '$lib/utils/save-coordinator';
	import { thinkingSupportOf, thinksAlways } from '$lib/utils/thinking-support';
	import {
		buildReflectionAnswers,
		getReflectionAnswersError,
		type AiUsage,
		type ReflectionAnswerDrafts
	} from '$lib/utils/reflection-questions';
	import { formatEpoch, getDueCountdown, resolveErrorMessage } from '$lib/utils/education';
	import {
		applySourceMapChange,
		normalizeSourceRuns,
		provenanceSegmentsToSourceRuns,
		sourceRunsToProvenanceSegments
	} from '$lib/utils/writing-source-map';
	import type { SourceRun } from '$lib/utils/writing-source-map';
	import {
		autosaveWritingSession,
		createEditorOperations,
		createProvenanceSegments,
		createWritingVersion,
		getWritingProcessSummary,
		resetDraftBaseline,
		setWritingSessionActiveChat,
		submitAssignment,
		getCurrentAssignmentChallenge
	} from '$lib/apis/education';
	import { updateFolderById } from '$lib/apis/folders';
	import { updateNoteById } from '$lib/apis/notes';

	export let scope: 'assignment' | 'personal' = 'assignment';
	export let projectBaseUrl = '/me/writing';
	export let loadWorkspace: () => Promise<any>;

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	let loaded = false;
	let loadError = '';
	let assignment = null;
	let review = null;
	let effectiveDueAt = null;
	let writingSession = null;
	let workspaceProject = null;
	let workspaceNote = null;
	let currentChatId = '';
	let editor = null;
	let noteJson = null;
	let noteText = '';
	let noteHtml = '';
	let noteTitle = '';
	let saveStatusKey = 'Unsaved';
	let saving = false;
	let showSubmitModal = false;
	let showMobileDraft = false;
	// 提交前的读者试读。质疑读者不进聊天框，所以它的状态挂在写作面板这一侧。
	let showChallenge = false;
	let challengeDetail = null;
	let selectedModelId = '';
	// 老师允许时学生可以把辅导对话的思考关掉;只在所选模型支持思考控制时出现,否则开关没有效果。
	let canSwitchThinking = false;
	let thinkingOn = true;
	let isSubmitted = false;
	let titleSaving = false;
	let isPastDue = false;
	let isReadOnly = false;
	let canSubmitAssignment = false;
	let isSubmitting = false;
	let showSubmissionHistory = false;
	// 单对话内分节：历史消息全部保留为只读留痕，服务端按最新界标裁剪发给模型的历史。
	// 本轮已讨论问题台账：唯一持久化在服务端 Chat.meta，学生端只做展示与状态切换。
	let discussionLedger: DiscussionLedgerItem[] = [];
	const addQuoteToLedger = async (quote: string, source: string) => {
		if (!writingSession?.id) return;
		try {
			const result = await createDiscussionLedgerItem(localStorage.token, writingSession.id, {
				summary: quote.slice(0, 300),
				source
			});
			discussionLedger = result.discussion_ledger ?? [];
		} catch (error) {
			console.error(error);
			toast.error(t('台账保存失败，请重试。'));
		}
	};
	const locateLedgerSummary = (summary: string) => {
		if (!highlightQuote(editor, summary)) toast.info(t('该原句可能已被你修改。'));
	};

	let conversationSections: ConversationSection[] = [];
	let openingSection = false;
	// 追问对话由后端强制路由到追问模型：输入框的固定模型标签必须显示实际生效的那个模型。
	$: fixedTeachingModel = teachingSummary?.follow_up
		? { ...teachingSummary, id: teachingSummary.follow_up.id, name: teachingSummary.follow_up.name }
		: teachingSummary;
	// 平台故障时允许无初读提交；只有服务端确认存在可证的平台侧初读失败才为真。
	let canSubmitWithoutFirstRead = false;
	let firstReadBypassReason: string | null = null;
	let bypassConfirmOpen = false;
	let bypassFirstRead = false;

	let nowTick = Date.now();
	let countdownIntervalId: ReturnType<typeof setInterval> | null = null;

	const MAX_SAVE_RETRIES = 3;
	const SAVE_RETRY_DELAYS_MS = [2000, 4000, 8000];
	let saveRetryAttempt = 0;
	let saveRetryTimer: ReturnType<typeof setTimeout> | null = null;
	let hasUnsavedFailure = false;
	let saveProblem: WritingSaveProblem | null = null;
	let localSafe = true;
	let recoveryBackups: WritingBackup[] = [];
	let backupStore: ReturnType<typeof createWritingBackup<any>> | null = null;
	let recoveredBackup: WritingBackup | null = null;
	let pendingVersion: { key: string; id: string; text: string; runs: SourceRun[] } | null = null;
	let lastSavedDocument = '';
	let chatSaveBlocked = false;
	let disposed = false;
	let loadGeneration = 0;
	let pendingDraft: import('$lib/apis/education/types').PendingWritingDraft | null = null;
	let chatLoading = true;
	let sidebarGeneration = 0;
	$: if (loaded && !chatLoading && sidebarGeneration !== loadGeneration) {
		sidebarGeneration = loadGeneration;
		void refreshWorkspaceSidebar();
	}
	let releaseRetry: (() => void) | null = null;
	// 返回是否真的写进了本浏览器备份：调用方据此决定能不能继续做会覆盖本地稿的动作。
	const backupDraft = () => {
		if (!writingSession || !backupStore) return false;
		try {
			backupStore.write({
				document: noteJson ?? textDocument(noteText),
				runs: sourceRuns,
				operations: unsavedOperations,
				baseline: writingSession.draft_baseline_at ?? null,
				pendingVersion
			});
			localSafe = true;
			return true;
		} catch {
			localSafe = false;
			return false;
		}
	};
	const copyDraft = async () => {
		try {
			await navigator.clipboard.writeText(noteText);
			toast.success(t('全文已复制。'));
		} catch {
			toast.error(t('复制失败，请下载文字备份。'));
		}
	};
	const downloadDraft = () => downloadWritingBackup(noteJson ?? textDocument(noteText));
	const discardBackup = (backup: WritingBackup) => {
		try {
			backupStore?.discard(backup);
			recoveryBackups = recoveryBackups.filter((item) => item.id !== backup.id);
		} catch {
			localSafe = false;
		}
	};
	const restoreBackup = (backup: WritingBackup) => {
		if (editorLocked || saving) return;
		if (backup.data.baseline !== (writingSession.draft_baseline_at ?? null)) {
			toast.error(t('初稿起点已变化，请下载备份后核对，不能直接覆盖当前稿件。'));
			return;
		}
		noteJson = structuredClone(backup.data.document);
		noteText = documentText(noteJson);
		noteHtml = '';
		lastText = noteText;
		sourceRuns = structuredClone(backup.data.runs);
		unsavedOperations = structuredClone(backup.data.operations);
		clientOperationSequence = Math.max(0, ...unsavedOperations.map((op) => op.client_sequence + 1));
		pendingVersion = backup.data.pendingVersion;
		recoveredBackup = backup;
		recoveryBackups = recoveryBackups.filter((item) => item.id !== backup.id);
		scheduleSave();
	};
	const retrySave = () => {
		if (autoSaveTimer) clearTimeout(autoSaveTimer);
		autoSaveTimer = null;
		void persistDraft('manual', { force: true });
	};
	// 冲突时先保住本地稿，再换成服务器上的最新稿件；不静默丢弃未同步内容。
	const reloadLatestDraft = async () => {
		// 备份没写成功就中止：重新加载会用服务器内容覆盖本地稿，备份失败等于静默丢稿。
		if (!backupDraft()) {
			toast.error(t('本浏览器无法备份稿件，已取消重新加载。请先复制全文或下载文字备份。'));
			return;
		}
		// 只有真正加载成功才清保存提示、才报成功；加载失败或被更新的加载抢占时保持原状。
		if (!(await load())) return;
		chatSaveBlocked = false;
		toast.info($i18n.t('已重新加载最新稿件。未同步的内容保留在本浏览器备份里。'));
	};
	const loginAgain = () => {
		backupDraft();
		void goto(`/auth?redirect=${encodeURIComponent($page.url.pathname + $page.url.search)}`);
	};

	let aiUsage: AiUsage = null;
	let reflectionDrafts: ReflectionAnswerDrafts = {};

	let lastText = '';
	// 最近一次真正落成版本的正文，用来跳过「内容没变」的自动保存。
	let lastVersionedDocument = '';
	let pendingSource: null | {
		sourceType: string;
		sourceMessageId?: string | null;
		text?: string;
		// 随这次改动的编辑器操作一起记下的附加信息(如导入的文件名)。
		metadata?: Record<string, unknown> | null;
	} = null;
	let sourceRuns: SourceRun[] = [];
	let clarificationAnsweredCount: number | null = null;
	let processSummaryRequest = 0;

	const refreshProcessSummary = async () => {
		if (!writingSession) return;
		const request = ++processSummaryRequest;
		try {
			const summary = await getWritingProcessSummary(localStorage.token, writingSession.id);
			if (!disposed && request === processSummaryRequest) {
				clarificationAnsweredCount = summary.clarification_answered_count;
			}
		} catch (error) {
			if (request === processSummaryRequest) clarificationAnsweredCount = null;
			console.error(error);
		}
	};
	let unsavedOperations = [];
	let clientOperationSequence = 0;
	let autoSaveTimer: ReturnType<typeof setTimeout> | null = null;
	let lastPersistedActiveChatId: string | null | undefined = undefined;

	const isAssignment = scope === 'assignment';
	$: activeDueAt = isAssignment ? (effectiveDueAt ?? assignment?.due_at ?? null) : null;
	$: isPastDue = activeDueAt ? activeDueAt * 1000 <= nowTick : false;
	// 已批改即定稿:只有老师退回(review_status 变回 returned)才重新解锁。
	$: isGraded = review?.review_status === 'reviewed';
	$: isReadOnly = isAssignment && isGraded;
	// capabilities 在 Model 类型里是 object,运行时是各项能力的开关表,按宽类型读。
	$: selectedModelThinks = Boolean(
		(
			($models ?? []).find((model) => model.id === selectedModelId)?.info?.meta?.capabilities as
				| { reasoning?: boolean }
				| undefined
		)?.reasoning
	);
	$: showThinkingSwitch =
		assignment?.task_mode !== 'revise_argument' &&
		isAssignment &&
		canSwitchThinking &&
		selectedModelThinks &&
		!isReadOnly;
	// 关不掉思考的模型:开关不可用(写明始终开着),也不发「关」;服务端同样会退到最低档。
	$: thinkingAlwaysOn = thinksAlways(thinkingSupportOf($models, selectedModelId));
	// 修订初稿作业:还没交初稿时只显示初稿步骤,编辑器、左侧对话和提交都锁着(后端同样拒绝)。
	$: needsDraftBaseline =
		isAssignment &&
		isRevision(assignment?.task_mode) &&
		!writingSession?.draft_baseline_at &&
		!isReadOnly;
	$: canSubmitAssignment = isAssignment && !isGraded && !needsDraftBaseline;
	// 确认后回到对话阅读开场；不替学生自动发送提问。
	const onDraftBaselineSubmitted = async () => {
		await load(true);
		showMobileDraft = false;
	};
	// 交作业之前可以撤回初稿重来:基线、正文、写作过程和本作业的对话一起删掉。
	// 交过一次(含退回重交)基线就锁定。
	$: canWithdrawDraft =
		isAssignment &&
		isRevision(assignment?.task_mode) &&
		!!writingSession?.draft_baseline_at &&
		!isReadOnly &&
		!isSubmitted &&
		!readingLocked &&
		!chatLoading &&
		!review;
	let showWithdrawDraftConfirm = false;
	$: if (!canWithdrawDraft) showWithdrawDraftConfirm = false;
	const withdrawDraft = async () => {
		if (!canWithdrawDraft) return;
		// 正在存的那一笔落库前删掉会被它写回来,等它存完再撤。
		if (saving) throw new Error(t('Saving. Please try again in a moment.'));
		const hadPendingSave = autoSaveTimer !== null;
		if (autoSaveTimer) clearTimeout(autoSaveTimer);
		autoSaveTimer = null;
		try {
			await resetDraftBaseline(localStorage.token, writingSession.id);
		} catch (error) {
			if (hadPendingSave && !disposed) scheduleSave();
			throw new Error(resolveErrorMessage(error, t));
		}
		unsavedOperations = [];
		pendingSource = null;
		try {
			backupStore?.clear();
		} catch {
			localSafe = false;
		}
		lastPersistedActiveChatId = null;
		// 撤回后回到第一步,通读结论、补看和「替学生发首轮」都作废。不先清掉的话,跳回作业页、
		// 重新加载完之前开场白会被当成新对话自动发出去,留下一段没有初稿的空对话。
		if (revisionTimer) clearTimeout(revisionTimer);
		revisionTimer = null;
		await goto(projectBaseUrl, { replaceState: true });
		await load();
		if (narrowLayout) showMobileDraft = true;
		void refreshFolderChatLists(workspaceProject?.id);
		void refreshChatList(localStorage.token, { refreshPinned: true });
		toast.success($i18n.t('First draft withdrawn. Submit your first draft again.'));
	};

	let readings: RevisionReading[] = [];
	const openReadingChat = (linkedChatId: string) => {
		// 初读由阅读接口创建对话，不经过 Chat 的新对话刷新路径。
		writingSession = { ...writingSession, active_chat_id: linkedChatId };
		void refreshFolderChatLists(workspaceProject?.id, { id: linkedChatId });
		void goto(`${projectBaseUrl}?chat=${linkedChatId}`, { replaceState: true });
	};
	$: if (loaded && readings.length && hasRevisionCoaching) {
		const linkedChatId = readings.find((record) => record.context?.chat_id)?.context.chat_id;
		if (linkedChatId && !currentChatId) {
			openReadingChat(linkedChatId);
		}
	}

	let stopReadingProgress: (() => void) | null = null;
	let readingBusy = false;
	// 工作区已收到确认稿，但辅导配置、阅读记录或模型选择可能仍在加载。
	let preparingReading = false;
	$: readingPending = (preparingReading && !isReadOnly) || readingBusy;
	$: needsFirstRead =
		isRevision(assignment?.task_mode) &&
		!readings.some((record) => record.purpose === 'first_read' && record.status === 'ready');
	$: readingProgressInChat =
		readings.some((record) => record.status === 'running') ||
		(readingPending && readings.length === 0);
	let chatReadingBusy = false;
	// 学生主动取消等待后，前端不再因为服务端仍在 running 而锁死编辑器；
	// 重新加载工作区、重新读取、刷新状态或新一次阅读（含聊天侧新发起的一轮回复）开始时恢复锁定。
	// 后端状态机不受影响。
	let readingDismissed = false;
	$: readingLocked =
		hasRevisionCoaching &&
		!isReadOnly &&
		!readingDismissed &&
		(readingPending || chatReadingBusy || readings.some((record) => record.status === 'running'));
	// 只有初读／复看（本地正在请求，或服务端仍有 running 记录）才给「取消等待」：
	// 聊天流式期间聊天区已有真正的「停止生成」，这里的取消只隐藏遮罩、什么也停不掉，
	// 会让学生误以为生成已中止。
	$: readingCancelable = readingPending || readings.some((record) => record.status === 'running');
	// 聊天侧新发起的一轮回复是一次新的等待：从 false → true 的边沿恢复锁定，取消状态不粘滞。
	let wasChatReadingBusy = false;
	$: if (chatReadingBusy !== wasChatReadingBusy) {
		wasChatReadingBusy = chatReadingBusy;
		if (chatReadingBusy) readingDismissed = false;
	}
	// 锁定开始的那一刻记下起点，界面上实时显示这一轮已经等了多久。
	let readingStartedAt = 0;
	let wasReadingLocked = false;
	$: if (readingLocked !== wasReadingLocked) {
		wasReadingLocked = readingLocked;
		if (readingLocked) readingStartedAt = Date.now();
	}
	$: editorLocked = isReadOnly || readingLocked || Boolean(currentChatId && chatLoading);
	// 阅读锁定看门狗：锁定期间超过阈值没有任何进展就判定「可能卡住」，把恢复控件交回给学生。
	let readingStuck = false;
	const readingWatchdog = createReadingWatchdog(() => {
		if (!disposed) readingStuck = true;
	});
	$: readingProgressKey = [
		readingLocked,
		readingBusy,
		chatReadingBusy,
		readings.map((record) => `${record.purpose}:${record.status}`).join(',')
	].join('|');
	$: if (readingProgressKey) {
		if (!readingLocked || chatReadingBusy) {
			// 没锁定、或正在流式输出（看得见的进展）时不计时，避免把正常的长回复误判成卡住。
			readingWatchdog.stop();
			readingStuck = false;
		} else {
			readingStuck = false;
			readingWatchdog.progress();
		}
	}
	// 恢复动作必须显式重新计时：服务端状态没变时 readingProgressKey 不变，响应式块不会重跑，
	// 看门狗一旦触发就再也不会重新武装，学生会被永久锁死且看不到恢复条。
	const rearmReadingWatchdog = () => {
		readingStuck = false;
		if (readingLocked && !chatReadingBusy) readingWatchdog.progress();
	};
	const rereadReading = () => {
		readingDismissed = false;
		rearmReadingWatchdog();
		// 不再强行清 readingBusy（会和仍在飞的旧请求竞态）；改由 runReading 用 force 接管，
		// 旧请求靠 readingRequestToken 失效。
		// 重读的是当前真正卡住的那一次阅读：写死 first_read 的话，复看 / 整段复看卡住时
		// 会去重跑已经完成的初读，学生仍然看不到任何进展。
		const running = readings.find((record) => record.status === 'running');
		void runReading(running?.purpose ?? 'first_read', { force: true });
	};
	const refreshReadingState = () => {
		readingDismissed = false;
		rearmReadingWatchdog();
		void refreshRevisionItems();
	};
	const cancelReading = () => {
		// 取消只停掉前端等待：让还在飞的请求与轮询失效、界面解锁，学生可以继续编辑或重新读取。
		// 后端那一次阅读照常跑完，状态以服务端为准，不改后端状态机。
		readingRequestToken += 1;
		readingBusy = false;
		preparingReading = false;
		stopReadingProgress?.();
		stopReadingProgress = null;
		if (revisionTimer) {
			clearTimeout(revisionTimer);
			revisionTimer = null;
		}
		readingWatchdog.stop();
		readingStuck = false;
		readingDismissed = true;
		toast.info(t('已取消等待。AI 阅读可能仍在后台进行，可以继续编辑，也可以稍后刷新状态。'));
	};
	let revisionTimer: ReturnType<typeof setTimeout> | null = null;
	const scheduleRevisionRefresh = () => {
		// 重新赋值前先清掉旧句柄，否则旧定时器句柄丢失，销毁时也清不掉。
		if (revisionTimer) clearTimeout(revisionTimer);
		revisionTimer = setTimeout(() => void refreshRevisionItems(), 4000);
	};
	let readingRequestToken = 0;
	$: hasRevisionCoaching =
		isAssignment && isRevision(assignment?.task_mode) && !!writingSession?.draft_baseline_at;
	const runReading = async (purpose: ReadingPurpose, options: { force?: boolean } = {}) => {
		const force = options?.force === true;
		if (disposed || (!force && readingBusy) || !writingSession?.id || isReadOnly) return;
		if (
			purpose !== 'first_read' &&
			assignment?.task_mode !== 'revise_argument' &&
			!selectedModelId
		) {
			toast.error($i18n.t('Please select a model.'));
			return;
		}
		// 每次请求一个单调递增的令牌：被 force 接管后，旧请求的返回与收尾都不再生效。
		const requestToken = ++readingRequestToken;
		readingDismissed = false;
		readingBusy = true;
		const baseline = writingSession.draft_baseline_at;
		const generation = loadGeneration;
		const token = localStorage.token;
		const current = () =>
			!disposed &&
			requestToken === readingRequestToken &&
			generation === loadGeneration &&
			token === localStorage.token &&
			writingSession.draft_baseline_at === baseline;
		const previous = readings.find((record) => record.purpose === purpose) ?? null;
		try {
			if (purpose !== 'first_read') await flushDraftBeforeChat();
			if (!current()) return;
			const sessionId = writingSession.id;
			stopReadingProgress?.();
			stopReadingProgress = pollReadingProgress(
				() => getRevisionReadings(localStorage.token, sessionId),
				(records) => {
					if (current() && writingSession?.id === sessionId) readings = records;
				}
			);
			const requested = await requestRevisionReading(
				token,
				sessionId,
				purpose,
				assignment?.task_mode === 'revise_argument' ? undefined : selectedModelId,
				{ force }
			);
			if (!current()) return;
			// 服务端仍在处理上一次阅读（没重新认领）时明确告诉学生，而不是静默无响应。
			if (
				previous &&
				requested &&
				requested.status === 'running' &&
				requested.id === previous.id &&
				requested.created_at === previous.created_at &&
				requested.sequence_no === previous.sequence_no
			) {
				toast.info(t('服务端仍在处理上一次阅读，请稍候。'));
			}
			stopReadingProgress?.();
			stopReadingProgress = null;
			const next = await getRevisionReadings(token, sessionId);
			if (!current()) return;
			readings = next;
			if (readings.some((record) => record.status === 'running')) scheduleRevisionRefresh();
		} catch (error) {
			if (current()) {
				toast.error(resolveErrorMessage(error, t));
				scheduleRevisionRefresh();
			}
		} finally {
			// 只有最新请求才能收尾：旧请求不能杀掉新请求的轮询器，也不能把界面标成不忙。
			if (requestToken === readingRequestToken) {
				stopReadingProgress?.();
				stopReadingProgress = null;
				readingBusy = false;
			}
		}
	};
	const refreshRevisionItems = async () => {
		if (!hasRevisionCoaching || !writingSession?.id) return;
		const generation = loadGeneration;
		try {
			const next = await getRevisionReadings(localStorage.token, writingSession.id);
			if (disposed || generation !== loadGeneration) return false;
			readings = next;
		} catch (error) {
			if (disposed || generation !== loadGeneration) return false;
			preparingReading = false;
			toast.error(resolveErrorMessage(error, t));
			return false;
		}
		await resumeRevisionReading();
		return true;
	};
	const resumeRevisionReading = async (startFirstRead = false) => {
		if (disposed || !hasRevisionCoaching) return;
		if (readings.some((r) => r.status === 'running') && !isReadOnly) {
			scheduleRevisionRefresh();
		} else if (revisionTimer) {
			clearTimeout(revisionTimer);
			revisionTimer = null;
		}
		if (
			startFirstRead &&
			!isReadOnly &&
			!readingBusy &&
			!readings.some((r) => r.purpose === 'first_read')
		) {
			preparingReading = true;
			await runReading('first_read');
		}
		preparingReading = false;
	};
	$: sameAsDraft =
		isAssignment &&
		isRevision(assignment?.task_mode) &&
		Boolean(writingSession?.draft_baseline_at) &&
		noteText.replace(/\s+/g, '') ===
			(writingSession?.draft_baseline_text ?? '').replace(/\s+/g, '');

	// 写作构成只在作业定稿后给学生看:写作中实时显示会让学生盯着比例重敲粘贴内容来刷数,
	// 数据先被毁掉。个人写作区教师看不到,没有刷数动机,照常显示。
	$: showComposition = !isAssignment || isReadOnly;
	// 定稿后作业要求、试读清单、留痕告知都只剩回看价值,默认收起,让批改结果排到最前。
	let showLockedDetails = false;
	$: lockedDetailsCollapsed = isAssignment && isReadOnly && !showLockedDetails;
	$: chatReadOnlyHint = needsDraftBaseline
		? $i18n.t('Submit your first draft on the right to unlock the AI chat.')
		: isReadOnly
			? $i18n.t('Graded. The conversation is view-only.')
			: '';
	// workspace 接口已校验活动对话。首次挂载直接使用它，避免先打开空对话再跳转、重复取历史。
	// 显式选择的对话优先；从零写作仍保留不带 chat 参数时新建对话的行为。
	$: currentChatId =
		$page.url.searchParams.get('chat') ??
		(isReadOnly || isRevision(assignment?.task_mode) ? (writingSession?.active_chat_id ?? '') : '');
	const getDefaultPersonalTitle = () => get(i18n).t('Untitled Writing');
	const normalizePersonalTitle = (value?: string | null) => {
		const normalized = value?.trim();
		if (!normalized || normalized === 'Untitled Writing') {
			return getDefaultPersonalTitle();
		}
		return normalized;
	};

	// 正文面板只在 lg(1024px)以上和对话并排;更窄(平板、和 Word 左右分屏)时改用底部浮条 + 正文抽屉。
	// 不能沿用全站的 $mobile(768px):768～1023 之间面板被 lg:flex 藏掉、浮条又不出,
	// 学生既看不到正文,也找不到提交按钮。
	let viewportWidth = typeof window === 'undefined' ? 1280 : window.innerWidth;
	$: narrowLayout = viewportWidth < 1024;
	// 写作面板默认约占视口一半;用户拖过之后由 ResizableSidePanel 记住。
	const defaultPanelWidth =
		typeof window === 'undefined' ? 600 : Math.max(600, Math.round(window.innerWidth * 0.48));
	// 面板再宽,正文也只占中间这一栏:一行四十来个汉字,读改都不费劲。
	const WRITING_COLUMN = 'max-w-[46rem]';

	$: isResubmitDeadline = review?.review_status === 'returned';
	$: formattedDueAt = formatEpoch(effectiveDueAt);
	$: dueCountdown =
		isAssignment && effectiveDueAt ? getDueCountdown(effectiveDueAt, nowTick) : null;
	$: dueLabelKey = isResubmitDeadline ? 'Resubmit before' : 'Due At';
	$: dueColorClass = isResubmitDeadline
		? 'font-medium text-rose-600 dark:text-rose-400'
		: (dueCountdown?.className ?? 'text-gray-500 dark:text-gray-400');

	$: saveStatusDisplay =
		saveStatusKey === 'Retrying...' && saveRetryAttempt > 0
			? `${$i18n.t('Retrying...')} (${saveRetryAttempt}/${MAX_SAVE_RETRIES})`
			: $i18n.t(saveStatusKey);

	$: reflectionQuestions = assignment?.reflection_questions ?? [];

	const getReflectionDraftKey = () => `education:reflection-draft:${assignment?.id ?? ''}`;
	// 修订初稿作业不问「用了 AI 吗」：首轮通读是平台替学生发起的，一定用了（后端同样这样记）。
	$: asksAiUsage = !(isAssignment && isRevision(assignment?.task_mode));

	// 草稿按题目 id 存；教师中途改了题，对不上的旧答案提交时自然被丢弃。
	const loadReflectionDraft = () => {
		if (!isAssignment || !assignment?.id) return;
		if (!asksAiUsage) aiUsage = 'used';
		try {
			const raw = localStorage.getItem(getReflectionDraftKey());
			if (!raw) return;
			const draft = JSON.parse(raw);
			if (asksAiUsage) {
				aiUsage = draft?.aiUsage === 'used' || draft?.aiUsage === 'none' ? draft.aiUsage : null;
			}
			reflectionDrafts = Object.fromEntries(
				Object.entries((draft?.answers ?? {}) as typeof reflectionDrafts).filter(
					([id]) =>
						draft?.questionSignatures?.[id] ===
						reflectionAnswerSignature(reflectionQuestions.find((q) => q.id === id))
				)
			);
		} catch (error) {
			console.error(error);
		}
	};

	const saveReflectionDraft = () => {
		if (!isAssignment || !assignment?.id) return;
		try {
			localStorage.setItem(
				getReflectionDraftKey(),
				JSON.stringify({
					aiUsage,
					answers: reflectionDrafts,
					questionSignatures: Object.fromEntries(
						reflectionQuestions.map((q) => [q.id, reflectionAnswerSignature(q)])
					)
				})
			);
		} catch (error) {
			console.error(error);
		}
	};

	const clearReflectionDraft = () => {
		if (!isAssignment || !assignment?.id) return;
		try {
			localStorage.removeItem(getReflectionDraftKey());
		} catch (error) {
			console.error(error);
		}
	};

	const makeSegment = (
		sourceType: string,
		segmentText: string,
		sourceMessageId?: string | null
	) => ({
		segment_id: crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`,
		source_type: sourceType,
		segment_text: segmentText,
		source_message_id: sourceMessageId ?? null,
		start_offset: null,
		end_offset: null,
		metadata_json: null
	});

	const makeBatchId = () =>
		crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;

	const queueOperation = (operation) => {
		unsavedOperations = [
			...unsavedOperations,
			{
				...operation,
				occurred_at_ms: Date.now(),
				client_sequence: clientOperationSequence++
			}
		];
	};

	const updateTrackedOperation = (batchId: string, payload: Record<string, unknown>) => {
		unsavedOperations = unsavedOperations.map((operation) =>
			operation.batch_id === batchId ? { ...operation, ...payload } : operation
		);
	};

	const extractInsertedSegment = (prev: string, next: string) => {
		if (next.length <= prev.length) return null;

		let start = 0;
		while (start < prev.length && prev[start] === next[start]) {
			start += 1;
		}

		let end = 0;
		while (
			end < prev.length - start &&
			prev[prev.length - 1 - end] === next[next.length - 1 - end]
		) {
			end += 1;
		}

		const inserted = next.slice(start, next.length - end);
		if (!inserted.trim()) return null;

		return { inserted, startOffset: start, endOffset: start + inserted.length };
	};

	const extractTextDiff = (prev: string, next: string) => {
		if (prev === next) return null;

		let start = 0;
		while (start < prev.length && start < next.length && prev[start] === next[start]) {
			start += 1;
		}

		let prevEnd = prev.length - 1;
		let nextEnd = next.length - 1;
		while (prevEnd >= start && nextEnd >= start && prev[prevEnd] === next[nextEnd]) {
			prevEnd -= 1;
			nextEnd -= 1;
		}

		return {
			startOffset: start,
			endOffset: start + Math.max(nextEnd - start + 1, 0),
			insertedText: next.slice(start, nextEnd + 1),
			deletedText: prev.slice(start, prevEnd + 1)
		};
	};

	const scheduleSave = () => {
		backupDraft();
		saveStatusKey = 'Saving...';
		if (autoSaveTimer) clearTimeout(autoSaveTimer);
		autoSaveTimer = setTimeout(() => {
			autoSaveTimer = null;
			void persistDraft('autosave');
		}, 1200);
	};

	const performPersistDraft = async (triggerType: WritingVersionTrigger = 'autosave') => {
		if (!writingSession || isReadOnly || disposed) return;
		saving = true;
		hasUnsavedFailure = false;
		saveRetryAttempt = 0;
		saveStatusKey = 'Saving...';

		// Every request in this save uses the same captured document and operation batch.
		const draft = structuredClone({
			json: noteJson,
			html: noteHtml,
			text: noteText,
			runs: sourceRuns,
			operations: unsavedOperations
		});
		const documentKey = JSON.stringify(draft.json);
		let version = pendingVersion?.key === documentKey ? { id: pendingVersion.id } : null;
		for (let attempt = 0; attempt <= MAX_SAVE_RETRIES; attempt += 1) {
			try {
				if (pendingVersion && pendingVersion.key !== documentKey) {
					await createProvenanceSegments(localStorage.token, writingSession.id, {
						version_id: pendingVersion.id,
						replace_existing: true,
						segments: sourceRunsToProvenanceSegments(pendingVersion.text, pendingVersion.runs)
					});
					pendingVersion = null;
					backupDraft();
				}
				await autosaveWritingSession(localStorage.token, writingSession.id, {
					content_json: draft.json,
					content_html: draft.html,
					content_text: draft.text,
					save_reason: triggerType
				});

				// Selection changes do not create versions; text, formatting and image changes do.
				if (!version && documentKey !== lastVersionedDocument) {
					version = await createWritingVersion(localStorage.token, writingSession.id, {
						trigger_type: triggerType,
						content_json: draft.json,
						content_text: draft.text
					});
					lastVersionedDocument = documentKey;
					pendingVersion = { key: documentKey, id: version.id, text: draft.text, runs: draft.runs };
					backupDraft();
				}

				for (let offset = 0; offset < draft.operations.length; offset += 1000) {
					const batch = draft.operations.slice(offset, offset + 1000);
					await createEditorOperations(localStorage.token, writingSession.id, {
						operations: batch
					});
					const savedSequences = new Set(batch.map((operation) => operation.client_sequence));
					unsavedOperations = unsavedOperations.filter(
						(operation) => !savedSequences.has(operation.client_sequence)
					);
				}

				// 正文没变时不会开新版本，来源分布同样没变，不必重写 source map。
				if (version) {
					await createProvenanceSegments(localStorage.token, writingSession.id, {
						version_id: version.id,
						replace_existing: true,
						segments: sourceRunsToProvenanceSegments(draft.text, draft.runs)
					});
				}

				// 这个胶囊只报自动保存状态。之前提交后它显示「已提交」，和旁边的绿色
				// 提交徽标撞成两个「已提交」；更糟的是学生提交后继续改稿，每存一次它
				// 又变回「已提交」，而这版草稿其实还没重新提交。
				saveStatusKey =
					JSON.stringify(noteJson) === documentKey && unsavedOperations.length === 0
						? 'Saved'
						: 'Saving...';
				lastSavedDocument = documentKey;
				pendingVersion = null;
				saveProblem = null;
				if (JSON.stringify(noteJson) === documentKey && unsavedOperations.length === 0) {
					try {
						backupStore?.clear();
						if (recoveredBackup) backupStore?.discard(recoveredBackup);
						recoveredBackup = null;
					} catch {
						localSafe = false;
					}
				} else backupDraft();
				if (version) materialsRefresh += 1;
				hasUnsavedFailure = false;
				saveRetryAttempt = 0;
				saving = false;
				return;
			} catch (error) {
				saveProblem = writingSaveProblem(error);
				backupDraft();

				if (disposed || !saveProblem.retryable || attempt >= MAX_SAVE_RETRIES) {
					hasUnsavedFailure = true;
					saveStatusKey = 'Save failed';
					saveRetryAttempt = 0;
					saving = false;
					return;
				}

				saveRetryAttempt = attempt + 1;
				saveStatusKey = 'Retrying...';
				await new Promise<void>((resolve) => {
					releaseRetry = resolve;
					saveRetryTimer = setTimeout(
						resolve,
						Math.max(SAVE_RETRY_DELAYS_MS[attempt], saveProblem?.retryAfterMs || 0)
					);
				});
				saveRetryTimer = null;
				releaseRetry = null;
				if (disposed) {
					saving = false;
					return;
				}
			}
		}
	};

	const runPersistDraft = createSerializedSaveRunner(performPersistDraft);

	const persistDraft = async (triggerType: WritingVersionTrigger = 'autosave', options = {}) => {
		return runPersistDraft(triggerType, options);
	};

	// 发给 AI 之前把防抖窗口里还没存的正文立即存掉：后端每轮注入的是最近一次保存的正文，
	// 并按保存时间判断学生在 AI 上次回复之后改没改稿。
	// 最多等 5 秒；未保存成功就保留消息并停止发送，不能让 AI 把旧稿当成新改稿。
	const flushDraftBeforeChat = async () => {
		const block = (message: string): never => {
			chatSaveBlocked = true;
			if (narrowLayout) showMobileDraft = true;
			throw new Error(t(message));
		};
		if (recoveryBackups.length) block('请先处理本地备份，再发送消息。输入的消息已保留。');
		if (autoSaveTimer) {
			clearTimeout(autoSaveTimer);
			autoSaveTimer = null;
		}
		if (
			saving ||
			hasUnsavedFailure ||
			unsavedOperations.length ||
			JSON.stringify(noteJson) !== lastSavedDocument
		) {
			const saved = await waitForWritingSave(persistDraft('autosave', { force: true }));
			if (
				!saved ||
				hasUnsavedFailure ||
				unsavedOperations.length ||
				JSON.stringify(noteJson) !== lastSavedDocument
			)
				block('稿件尚未保存成功，请先重试保存，再点击发送。输入的消息已保留。');
		}
		await refreshTeachingSummary();
		chatSaveBlocked = false;
	};

	const saveTitle = async () => {
		if (isAssignment || !workspaceNote?.id || titleSaving) return;
		const nextTitle = noteTitle.trim() || getDefaultPersonalTitle();
		if (nextTitle === workspaceNote?.title) {
			noteTitle = nextTitle;
			return;
		}

		titleSaving = true;
		try {
			workspaceNote = await updateNoteById(localStorage.token, workspaceNote.id, {
				...workspaceNote,
				title: nextTitle
			});
			noteTitle = normalizePersonalTitle(workspaceNote.title);
			if (workspaceProject) {
				workspaceProject = await updateFolderById(localStorage.token, workspaceProject.id, {
					...workspaceProject,
					name: nextTitle
				});
				selectedFolder.set(workspaceProject);
			}
		} catch (error) {
			toast.error(`${error}`);
		} finally {
			titleSaving = false;
		}
	};

	const handleContentChange = (content) => {
		// 两类事件都不是学生在改稿，必须一起挡掉：
		// docChanged=false 是选区变化；文字、格式和图片变化都需要保存。
		// programmatic 是本组件自己把正文灌进编辑器（挂载和每次 value 同步）。
		// 灌入前编辑器是空文档，ProseMirror 照样报 docChanged=true，
		// 只看 docChanged 会把它当成学生清空全文：整篇记一次删除、source map
		// 被清掉，回填后又整体标成 user_typed，还会喂出假的「疑似未标注导入」。
		// 挡掉这两类之后，剩下的空文档就真是学生全选删光，如实留痕。
		if (editorLocked || !content.docChanged || content.programmatic) return;
		// 正文文本一律按后端 document_text 的口径从 JSON 重算：公式投影、块分隔与首尾裁剪
		// 都必须与服务端逐字一致，否则来源映射偏移量会整体错位、公式之后的片段被静默丢弃。
		const nextText = content.json ? documentText(content.json) : (content.text ?? content.md ?? '');

		noteJson = content.json;
		noteHtml = content.html;
		noteText = nextText;
		const diff = extractTextDiff(lastText, noteText);
		const sourceType = pendingSource?.sourceType ?? 'user_typed';
		const sourceMessageId = pendingSource?.sourceMessageId ?? null;

		sourceRuns = applySourceMapChange({
			previousText: lastText,
			nextText: noteText,
			runs: sourceRuns,
			source: { sourceType, sourceMessageId }
		});

		if (diff) {
			let opType = 'keyboard_input';
			if (diff.insertedText && diff.deletedText) opType = 'replace';
			else if (diff.deletedText) opType = 'delete_text';
			else if (sourceType === 'ai_inserted') opType = 'ai_insert_clicked';
			else if (
				sourceType === 'ai_pasted' ||
				sourceType === 'external_paste' ||
				sourceType === 'paste'
			) {
				opType = 'paste_detected';
			}

			queueOperation({
				op_type: opType,
				source_type: sourceType,
				start_offset: diff.startOffset,
				end_offset: diff.endOffset,
				inserted_text: diff.insertedText || null,
				deleted_text: diff.deletedText || null,
				batch_id: makeBatchId(),
				metadata_json: pendingSource?.metadata ?? null
			});
		}

		lastText = noteText;
		pendingSource = null;
		scheduleSave();
	};

	const insertAssistantContent = async (message) => {
		if (editorLocked || !editor) return;
		const preparedContent = prepareAssistantContentForWriting({
			content: `${message.content ?? ''}`
		});
		const insertedText = preparedContent.text;
		if (!insertedText) return;
		pendingSource = {
			sourceType: 'ai_inserted',
			sourceMessageId: message.id ?? null,
			text: insertedText
		};
		editor.chain().focus().insertContent(preparedContent.html).run();
	};

	// --- 导入文件 / 图片(从零写作作业) ----------------------------------------
	// 修订初稿作业的导入在交初稿那一步;从零写作没有那一步,导入直接进编辑器。
	// 导入的文字记为外部粘贴,并在操作里注明来自文件还是照片,老师在时间线上看得到。
	let showImportDialog = false;
	let importDialog: EditorImportDialog;
	let materialsRefresh = 0;
	// 正文插图的显性入口：只负责选文件，之后整条管线仍走既有图片导入（含用途选择与数量／体积校验）。
	let imageInput: HTMLInputElement;
	const pickImages = () => imageInput?.click();
	const onImagesPicked = async () => {
		const files = Array.from(imageInput?.files ?? []);
		if (imageInput) imageInput.value = '';
		if (!files.length || !importDialog) return;
		await importDialog.importFiles(files);
	};
	$: canImportIntoEditor = isAssignment && !needsDraftBaseline && !isReadOnly;

	const insertImportedText = async (text: string, mode: 'insert' | 'replace', info: ImportInfo) => {
		if (editorLocked || !editor) throw new Error($i18n.t('稿件暂时不可修改，请稍后再试。'));
		const document = info.document ?? textDocument(text);
		await attachWritingMaterials(
			localStorage.token,
			writingSession.id,
			(info.materials ?? (info.material ? [info.material] : [])).map(selectMaterial),
			mode === 'replace'
		);
		materialsRefresh += 1;
		pendingSource = {
			sourceType: 'external_paste',
			sourceMessageId: null,
			text,
			metadata: {
				import_kind: info.kind,
				file_names: info.names.slice(0, 8),
				...(info.modelId ? { model_id: info.modelId } : {})
			}
		};
		const chain = editor.chain().focus();
		(mode === 'replace' ? chain.selectAll() : chain).insertContent(document.content).run();
		// onChange 在事务里同步跑完;正文没变(没触发 onChange)时别让来源留给下一次键入。
		pendingSource = null;
	};

	const copyAssistantContentWithSource = async (message) => {
		const preparedContent = prepareAssistantContentForWriting({
			content: `${message.content ?? ''}`
		});
		if (message.selectionCopy) {
			queueOperation({
				op_type: 'ai_reply_selection_copied',
				source_type: 'ai_pasted',
				start_offset: null,
				end_offset: null,
				inserted_text: null,
				deleted_text: null,
				batch_id: makeBatchId(),
				metadata_json: {
					source_message_id: message.id ?? null,
					copy_length: preparedContent.text.length
				}
			});
			scheduleSave();
			return;
		}

		await navigator.clipboard.write([
			new ClipboardItem({
				'text/html': new Blob([preparedContent.html], { type: 'text/html' }),
				'text/plain': new Blob([preparedContent.text], { type: 'text/plain' }),
				'application/x-openwebui-ai-snippet+json': new Blob(
					[
						JSON.stringify({
							sourceType: 'ai_pasted',
							sourceMessageId: message.id ?? null,
							text: preparedContent.text
						})
					],
					{ type: 'application/x-openwebui-ai-snippet+json' }
				)
			})
		]);
		queueOperation({
			op_type: 'ai_copy_button_clicked',
			source_type: 'ai_pasted',
			start_offset: null,
			end_offset: null,
			inserted_text: null,
			deleted_text: null,
			batch_id: makeBatchId(),
			metadata_json: {
				source_message_id: message.id ?? null,
				copy_length: preparedContent.text.length
			}
		});
		scheduleSave();
		toast.success($i18n.t('Copied with source'));
	};

	// --- 提交前的读者试读 ---------------------------------------------------
	// 试读挂在提交动作上，不做常驻入口：正文还是空白时进去被连问三轮毫无意义。
	// 顺序是 试读 -> 收尾清单 -> 反思 -> 提交。

	$: challengeEnabled = isAssignment && assignment?.challenge_enabled === true;
	$: challengeSettledThisRound =
		challengeDetail?.session?.status === 'completed' ||
		challengeDetail?.session?.status === 'skipped';
	const refreshChallenge = async () => {
		if (!isAssignment || !assignment?.challenge_enabled || !writingSession?.id) {
			challengeDetail = null;
			return;
		}
		try {
			challengeDetail = await getCurrentAssignmentChallenge(
				localStorage.token,
				assignment.id,
				writingSession.id
			);
		} catch (error) {
			// 试读读不出来不该挡住写作，静默退回「本轮还没试读」。
			challengeDetail = null;
		}
	};

	const refreshSubmissionSettings = async () => {
		const workspace = await loadWorkspace();
		const previousQuestions = assignment?.reflection_questions ?? [];
		const next = workspace.assignment;
		const changed = assignment?.config_revision !== next.config_revision;
		reflectionDrafts = retainApplicableReflectionDrafts(
			previousQuestions,
			next.reflection_questions,
			reflectionDrafts
		);
		assignment = next;
		review = workspace.review;
		effectiveDueAt = workspace.effective_due_at;
		if (changed) toast.info($i18n.t('作业设置已更新，请重新核对要求与反思题。'));
		saveReflectionDraft();
	};
	const openSubmitFlow = async () => {
		if (editorLocked || needsFirstRead) return;
		try {
			await refreshSubmissionSettings();
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
			return;
		}
		if (!canSubmitAssignment || editorLocked) return;
		if (!challengeEnabled || challengeSettledThisRound) {
			showSubmitModal = true;
			return;
		}
		if (!selectedModelId) {
			toast.error($i18n.t('Pick a model before the read-through.'));
			return;
		}
		// 试读针对的是服务端最新的那一稿，所以先把当前草稿落盘再开。
		await persistDraft('manual', { force: true });
		if (hasUnsavedFailure) {
			toast.error(t(saveProblem?.message ?? '保存尚未完成，请先处理保存问题再提交。'));
			return;
		}
		showChallenge = true;
	};

	const onChallengeDetailChange = (next) => {
		challengeDetail = next;
	};

	const closeChallengeAndRevise = () => {
		showChallenge = false;
	};

	const closeChallengeAndSubmit = () => {
		showChallenge = false;
		showSubmitModal = true;
	};

	const submit = async () => {
		if (!canSubmitAssignment || editorLocked || isSubmitting) return;
		if (needsFirstRead && !bypassFirstRead) return;
		const reflectionError = getReflectionAnswersError(
			reflectionQuestions,
			aiUsage,
			reflectionDrafts
		);
		if (reflectionError) {
			toast.error($i18n.t(reflectionError.key, reflectionError.params));
			return;
		}

		isSubmitting = true;
		try {
			await persistDraft('submit_preflight', { force: true });
			if (hasUnsavedFailure) {
				toast.error(t(saveProblem?.message ?? '保存尚未完成，请先处理保存问题再提交。'));
				return;
			}

			if (editorLocked) return;

			await submitAssignment(localStorage.token, assignment.id, {
				writing_session_id: writingSession.id,
				expected_config_revision: assignment.config_revision,
				final_content_json: noteJson,
				final_content_html: noteHtml,
				final_content_text: noteText,
				ai_used: aiUsage === 'used',
				allow_without_first_read: bypassFirstRead,
				reflection_answers: buildReflectionAnswers(reflectionQuestions, aiUsage, reflectionDrafts),
				data_completeness: {
					version_data_complete: true,
					editor_operations_complete: true,
					source_tracking_complete: true
				}
			});
			clearReflectionDraft();
			await load();
			toast.success($i18n.t('Assignment submitted'));
			await goto('/me/writing');
		} catch (error) {
			if (String(error?.detail ?? '').includes('settings changed'))
				await refreshSubmissionSettings();
			toast.error(resolveErrorMessage(error, t));
		} finally {
			isSubmitting = false;
		}
	};

	// 显式确认入口：只在服务端确认存在平台侧初读失败时出现，提交会如实记为非学生责任。
	const submitWithoutFirstRead = async () => {
		bypassConfirmOpen = false;
		bypassFirstRead = true;
		try {
			await submit();
		} finally {
			bypassFirstRead = false;
		}
	};

	const openConversationSection = async () => {
		if (openingSection || !writingSession?.id) return;
		openingSection = true;
		try {
			const result = await createConversationSection(localStorage.token, writingSession.id);
			conversationSections = result.sections;
			toast.success($i18n.t('已开启新对话段落，之前的对话保留为只读记录。'));
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			openingSection = false;
		}
	};

	const refreshWorkspaceSidebar = async () => {
		const generation = loadGeneration;
		const token = localStorage.token;
		const projectId = workspaceProject?.id;
		const activeChatId = writingSession?.active_chat_id;
		if (!projectId) return;
		try {
			// workspace 接口会创建项目或恢复其侧栏可见性，不能等发送新消息才刷新。
			await workspaceBackground(
				`sidebar:${token}:${projectId}`,
				() => refreshFolderChatLists(projectId, activeChatId ? { id: activeChatId } : null),
				() => !disposed && generation === loadGeneration && token === localStorage.token
			);
		} catch (error) {
			console.error('Failed to refresh writing sidebar:', error);
		}
	};

	// 返回是否真正加载成功：失败或被更新的加载抢占都返回 false，调用方不能据此报成功。
	const load = async (startFirstRead = false) => {
		const generation = ++loadGeneration;
		// 重新加载工作区会带回服务端的真实阅读状态：上一次「取消等待」不再粘滞，仍在 running 就重新锁定。
		readingDismissed = false;
		const token = localStorage.token;
		try {
			const workspace = await loadWorkspace();
			if (disposed || generation !== loadGeneration || token !== localStorage.token) return false;
			const initial =
				workspace.initial_state as import('$lib/apis/education/types').WorkspaceInitialState;
			// Missing required state is a failed load, never evidence that no initial reading exists.
			if (!initial || !Array.isArray(initial.readings))
				throw new Error('Workspace state is incomplete');
			assignment = workspace.assignment ?? null;
			review = workspace.review ?? null;
			effectiveDueAt = workspace.effective_due_at ?? null;
			canSwitchThinking = workspace.can_switch_thinking ?? false;
			canSubmitWithoutFirstRead = workspace.can_submit_without_first_read === true;
			firstReadBypassReason = workspace.first_read_bypass_reason ?? null;
			conversationSections = Array.isArray(workspace.conversation_sections)
				? workspace.conversation_sections
				: [];
			discussionLedger = Array.isArray(workspace.discussion_ledger)
				? workspace.discussion_ledger
				: [];
			bypassConfirmOpen = false;
			writingSession = {
				...workspace.writing_session,
				active_chat_id: workspace.active_chat_id ?? workspace.writing_session.active_chat_id
			};
			lastPersistedActiveChatId = writingSession.active_chat_id;
			readings = initial.readings;
			pendingDraft = initial.pending_draft;
			challengeDetail = initial.challenge;
			teachingSummary = initial.teaching_summary;
			preparingReading =
				startFirstRead &&
				isAssignment &&
				isRevision(assignment?.task_mode) &&
				!!writingSession?.draft_baseline_at &&
				!readings.some((record) => record.purpose === 'first_read');
			workspaceProject = workspace.project;
			workspaceNote = workspace.note;
			isSubmitted = workspace.writing_session?.status === 'submitted';
			saveStatusKey = 'Saved';
			noteJson = workspace.note?.data?.content?.json ?? null;
			noteHtml = workspace.note?.data?.content?.html ?? '';
			noteText = workspace.note?.data?.content?.md ?? '';
			noteTitle = normalizePersonalTitle(workspace.note?.title);
			lastText = noteText;
			lastVersionedDocument = JSON.stringify(noteJson);
			lastSavedDocument = lastVersionedDocument;
			saveProblem = null;
			hasUnsavedFailure = false;
			pendingVersion = null;
			unsavedOperations = [];
			backupStore = createWritingBackup(
				writingSession.owner_user_id ?? $user?.id ?? '',
				writingSession.id,
				'draft'
			);
			try {
				recoveryBackups = backupStore.list();
			} catch {
				localSafe = false;
			}
			sourceRuns = workspace.source_map?.length
				? provenanceSegmentsToSourceRuns(noteText, workspace.source_map)
				: normalizeSourceRuns([], noteText.length);
			selectedFolder.set(workspaceProject);
			// The workspace response contains all necessary initial business state.
			await tick();
			if (disposed || generation !== loadGeneration) return false;
			if (showComposition) void refreshProcessSummary();
			loaded = true;
			void resumeRevisionReading(startFirstRead);
			return true;
		} catch (error) {
			if (disposed || generation !== loadGeneration) return false;
			preparingReading = false;
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
			return false;
		}
	};

	onMount(() => {
		void load();
		if (isAssignment) {
			countdownIntervalId = setInterval(() => {
				nowTick = Date.now();
			}, 60000);
		}
	});

	onDestroy(() => {
		disposed = true;
		loadGeneration++;
		releaseRetry?.();
		readingWatchdog.stop();
		stopReadingProgress?.();
		if (revisionTimer) clearTimeout(revisionTimer);
		if (
			$selectedFolder?.meta?.mode === 'assignment_writing' ||
			$selectedFolder?.meta?.mode === 'personal_writing' ||
			$selectedFolder?.meta?.category === 'assignment_project' ||
			$selectedFolder?.meta?.category === 'personal_writing'
		) {
			selectedFolder.set(null);
		}
		if (countdownIntervalId) clearInterval(countdownIntervalId);

		// Leaving a page preserves the draft locally; no new request starts after disposal.
		const hasPendingDraft = autoSaveTimer !== null || unsavedOperations.length > 0;
		if (autoSaveTimer) clearTimeout(autoSaveTimer);
		if (saveRetryTimer) clearTimeout(saveRetryTimer);
		if (hasPendingDraft) {
			backupDraft();
		}
	});

	$: if (loaded && workspaceProject?.id && $selectedFolder?.id !== workspaceProject.id) {
		selectedFolder.set(workspaceProject);
	}

	$: if (
		loaded &&
		writingSession?.id &&
		currentChatId &&
		lastPersistedActiveChatId !== currentChatId
	) {
		lastPersistedActiveChatId = currentChatId;
		void setWritingSessionActiveChat(
			localStorage.token,
			writingSession.id,
			currentChatId || null
		).catch((error) => {
			console.error(error);
		});
	}
</script>

{#snippet withdrawDraftButton()}
	{#if canWithdrawDraft}
		<EduButton
			size="sm"
			variant="danger"
			aria-haspopup="dialog"
			on:click={() => (showWithdrawDraftConfirm = true)}
		>
			{$i18n.t('Withdraw first draft')}
		</EduButton>
	{/if}
{/snippet}

<svelte:window
	bind:innerWidth={viewportWidth}
	on:beforeunload={(event) => {
		if (autoSaveTimer || saving || hasUnsavedFailure || recoveryBackups.length) {
			event.preventDefault();
			event.returnValue = '';
		}
	}}
/>

{#if loaded}
	<!--
		写作是主任务,面板默认占约一半宽度(此前固定 600、上限 800,宽屏上只占四分之一,
		左边聊天区大片空白)。下限 560:再窄标题行右侧的徽标与按钮就把标题挤没了。
		不设上限,正文行长改由面板内部的居中栏(WRITING_COLUMN)控制 ——
		编辑器根节点带 min-w-full,会盖掉 prose 自带的 65ch 上限,只能在外面限宽。
	-->
	<Chat
		writingFolderId={workspaceProject?.id ?? null}
		bind:conversationLoading={chatLoading}
		{fixedTeachingModel}
		chatIdProp={currentChatId}
		{projectBaseUrl}
		responseInsertHandler={isReadOnly || isRevision(assignment?.task_mode)
			? null
			: insertAssistantContent}
		responseCopyHandler={copyAssistantContentWithSource}
		onToolCallCompleted={() => void refreshProcessSummary()}
		onSelectedModelsChange={(ids) => (selectedModelId = ids?.[0] ?? '')}
		beforeSend={flushDraftBeforeChat}
		allowFollowUps={!isRevision(assignment?.task_mode)}
		responseInsertLabel={'Insert to Writing'}
		readOnly={isReadOnly || needsDraftBaseline}
		revisionMode={hasRevisionCoaching}
		revisionReadings={readings}
		readingBusy={readingPending}
		bind:revisionResponseBusy={chatReadingBusy}
		onRetryReading={runReading}
		revisionDraftText={noteText}
		revisionBaselineText={writingSession?.draft_baseline_text ?? ''}
		reserveWorkspaceActions={narrowLayout}
		readOnlyHint={chatReadOnlyHint}
		disableContextActions={isRevision(assignment?.task_mode)}
		allowAssignmentWorkspaceChat={isAssignment}
		lockModelOverrides={isAssignment}
		lockModelSelection={isAssignment && isRevision(assignment?.task_mode)}
		extraRequestParams={showThinkingSwitch && !thinkingAlwaysOn && !thinkingOn
			? { thinking_level: 'off' }
			: {}}
		showRightPanel={!narrowLayout}
		rightPanelWidth={defaultPanelWidth}
		rightPanelMinWidth={560}
		rightPanelMaxWidth={null}
		rightPanelClassName="hidden lg:flex"
	>
		<svelte:fragment slot="input-accessory">
			{#if teachingSummary?.follow_up}
				<p class="px-4 py-1 text-xs text-gray-500 dark:text-gray-400">
					{$i18n.t('当前对话模型')}：{teachingSummary.follow_up.name}
				</p>
			{/if}
			{#if isAssignment && hasRevisionCoaching && !isReadOnly && currentChatId}
				<ConversationSections
					sections={conversationSections}
					busy={openingSection}
					disabled={openingSection || editorLocked || chatReadingBusy}
					on:open={openConversationSection}
				/>
			{/if}
			{#if canSubmitAssignment && needsFirstRead && !readingLocked}
				<div role="status" class="px-4 py-2 text-sm text-amber-700 dark:text-amber-300">
					{t('初稿已保存。请先完成 AI 初读，再提交作业。')}
					<button
						class="ml-2 underline"
						disabled={editorLocked}
						on:click={() => runReading('first_read')}
					>
						{t('重试初读')}
					</button>
					{#if canSubmitWithoutFirstRead}
						{#if bypassConfirmOpen}
							<span class="ml-2">
								{t(
									firstReadBypassReason === 'platform_first_read_stalled'
										? '平台的初读长时间没有返回。本次提交会如实记录为平台故障、非学生责任。'
										: '平台初读确实没有完成。本次提交会如实记录为平台故障、非学生责任。'
								)}
							</span>
							<button
								class="ml-2 underline"
								disabled={editorLocked || isSubmitting}
								on:click={submitWithoutFirstRead}
							>
								{t('确认因平台故障直接提交')}
							</button>
							<button class="ml-2 underline" on:click={() => (bypassConfirmOpen = false)}>
								{t('取消')}
							</button>
						{:else}
							<button
								class="ml-2 underline"
								disabled={editorLocked}
								on:click={() => (bypassConfirmOpen = true)}
							>
								{t('因平台故障直接提交')}
							</button>
						{/if}
					{/if}
				</div>
			{/if}
			{#if chatSaveBlocked || saveProblem || recoveryBackups.length}
				<p role="status" class="px-4 py-2 text-sm text-amber-700 dark:text-amber-300">
					{t(
						chatSaveBlocked
							? '消息尚未发送，输入已保留。请先处理稿件保存，再点击发送。'
							: '稿件需要处理保存问题，请查看写作区提示。'
					)}
					{#if narrowLayout}<button class="ml-2 underline" on:click={() => (showMobileDraft = true)}
							>{t('查看保存提示')}</button
						>{/if}
				</p>
			{/if}
			{#if showThinkingSwitch}
				<ThinkingSwitch bind:on={thinkingOn} alwaysOn={thinkingAlwaysOn} />
			{/if}
		</svelte:fragment>
		<div
			slot="right-panel"
			class="h-full w-full flex-col border-l border-gray-200 dark:border-gray-800 bg-stone-50 dark:bg-gray-900 lg:flex"
		>
			<div
				class="shrink-0 border-b border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-850 px-5 py-4 {needsDraftBaseline
					? 'max-h-[40%] overflow-y-auto'
					: ''}"
			>
				<div class="mx-auto w-full {WRITING_COLUMN}">
					<div class="flex items-start justify-between gap-4">
						<div class="min-w-0 flex-1">
							{#if isAssignment}
								<div class="text-base font-semibold text-gray-900 dark:text-gray-100">
									{assignment?.title}
								</div>
								<!-- 写作中的说明交给下方的留痕告知,这里只在提交后说明还能做什么 -->
								{#if isGraded || isPastDue || isSubmitted}
									<div class="text-xs text-gray-500 dark:text-gray-400">
										{#if isGraded}
											<!-- 退回重写是管理员开关,关着时老师没有退回入口,别让学生去找老师要 -->
											{$config?.features?.enable_education_return
												? $i18n.t('Graded. Ask your teacher to return it if you need to revise.')
												: $i18n.t('Graded. The assignment is now view-only.')}
										{:else if isPastDue}
											{$i18n.t(
												'You can still write and submit. Your teacher will see a late submission label.'
											)}
										{:else}
											{$i18n.t('Submitted. You can revise and resubmit until it is graded.')}
										{/if}
									</div>
								{/if}
								{#if effectiveDueAt && !isGraded}
									<div class="mt-1 text-xs {dueColorClass}">
										{#if !isResubmitDeadline && dueCountdown?.overdue}
											{$i18n.t('Overdue')}
										{:else}
											{$i18n.t(dueLabelKey)}: {formattedDueAt}
											{#if dueCountdown?.overdue}
												· {$i18n.t('Overdue')}
											{:else if dueCountdown}
												· {$i18n.t(dueCountdown.labelKey, dueCountdown.params)}
											{/if}
										{/if}
									</div>
								{/if}
							{:else}
								<input
									bind:value={noteTitle}
									class="mt-1 w-full rounded-2xl border border-gray-200 dark:border-gray-800 px-3 py-2 text-sm font-semibold text-gray-900 dark:text-gray-100 outline-none"
									placeholder={$i18n.t('Untitled Writing')}
									on:blur={saveTitle}
								/>
								<div class="mt-1 text-xs text-gray-500 dark:text-gray-400">
									{$i18n.t('Write freely. Autosaved.')}
								</div>
							{/if}
						</div>
						<div class="flex flex-wrap items-center justify-end gap-2">
							{#if isGraded}
								<div
									class="rounded-full bg-emerald-100 px-3 py-1 text-xs text-emerald-700 dark:text-emerald-300"
								>
									{$i18n.t('Reviewed')}
									{review?.score ?? ''}
								</div>
							{:else if isSubmitted}
								<div
									class="rounded-full bg-emerald-100 px-3 py-1 text-xs text-emerald-700 dark:text-emerald-300"
								>
									{$i18n.t('Submitted')}
								</div>
							{/if}
							{#if isAssignment && review}
								<button
									class="rounded-full border border-gray-200 dark:border-gray-800 px-3 py-1 text-xs text-gray-600 dark:text-gray-400 hover:bg-stone-100 dark:hover:bg-gray-800"
									on:click={() => (showSubmissionHistory = true)}
								>
									{$i18n.t('Submission History')}
								</button>
							{/if}
							{#if !isReadOnly}
								<div
									class="rounded-full bg-stone-100 dark:bg-gray-800 px-3 py-1 text-xs text-gray-600 dark:text-gray-400"
								>
									{saveStatusDisplay}
								</div>
							{/if}
							{@render withdrawDraftButton()}
							{#if canSubmitAssignment}
								<EduButton
									disabled={editorLocked || needsFirstRead || recoveryBackups.length > 0}
									variant="primary"
									on:click={() => {
										loadReflectionDraft();
										void openSubmitFlow();
									}}
								>
									{$i18n.t(isSubmitted ? 'Resubmit Assignment' : 'Submit Assignment')}
								</EduButton>
							{/if}
						</div>
					</div>
					{#if lockedDetailsCollapsed}
						<button
							aria-expanded={showLockedDetails}
							type="button"
							class="mt-2 text-xs font-medium text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:underline"
							on:click={() => (showLockedDetails = true)}
						>
							{challengeEnabled
								? $i18n.t('Show assignment requirements and read-through notes')
								: $i18n.t('Show assignment requirements')}
							<span class="ml-1 inline-flex align-middle"
								><DisclosureChevron open={showLockedDetails} /></span
							></button
						>
					{:else}
						<div transition:disclosureSlide>
							{#if isAssignment}
								<AssignmentBrief {assignment} />
								{#if hasRevisionCoaching && !isReadOnly && !isSubmitted && !readingLocked}
									<p class="mt-2 text-xs leading-relaxed text-gray-500">
										{$i18n.t(
											needsFirstRead
												? '初稿已保存。请先完成 AI 初读，再提交作业。'
												: '初稿已保存，还未交作业。你可以边聊边改，完成后点击「提交作业」。'
										)}
									</p>
								{/if}
								<ChallengeChecklist
									detail={challengeDetail}
									onDetailChange={onChallengeDetailChange}
									readonly={isReadOnly}
								/>
							{/if}
							<EduDataNotice {scope} collapsible class="mt-3" />
							{#if isAssignment && isReadOnly}
								<button
									aria-expanded={showLockedDetails}
									type="button"
									class="mt-2 text-xs font-medium text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:underline"
									on:click={() => (showLockedDetails = false)}
								>
									{$i18n.t('Collapse')}
									<span class="ml-1 inline-flex align-middle"
										><DisclosureChevron open={showLockedDetails} /></span
									></button
								>
							{/if}
						</div>
					{/if}
				</div>
			</div>
			<WritingSaveNotice
				problem={saveProblem}
				{localSafe}
				backups={recoveryBackups}
				busy={saving || readingLocked}
				readonly={isReadOnly}
				chatBlocked={chatSaveBlocked}
				onRetry={retrySave}
				onLogin={loginAgain}
				onCopy={copyDraft}
				onDownload={downloadDraft}
				onRestore={restoreBackup}
				onDiscard={discardBackup}
				onDownloadBackup={(backup) => downloadWritingBackup(backup.data.document)}
				onReload={reloadLatestDraft}
				{canWithdrawDraft}
				onWithdrawDraft={() => (showWithdrawDraftConfirm = true)}
			/>
			<ReadingLock
				locked={readingLocked}
				showProgress={!readingProgressInChat}
				retrying={readings.some(
					(record) => record.status === 'running' && record.context?.retrying
				)}
				stuck={readingStuck}
				onReread={rereadReading}
				onRefresh={refreshReadingState}
				startedAt={readingStartedAt}
				onCancel={readingCancelable ? cancelReading : null}
			>
				<div
					class="min-h-0 flex-1 overflow-y-auto px-5 py-5 {needsDraftBaseline
						? 'flex flex-col !overflow-hidden'
						: ''}"
				>
					<div
						class="mx-auto w-full {WRITING_COLUMN} {needsDraftBaseline
							? 'flex min-h-0 flex-1 flex-col'
							: ''}"
					>
						{#if isAssignment && review}
							<ReviewResultCard {review} assignment={review} onRevise={null} />
						{/if}
						{#if showComposition}
							<WritingComposition {sourceRuns} {clarificationAnsweredCount} />
						{/if}
						{#if needsDraftBaseline}
							<DraftBaselineStep
								minChars={assignment?.draft_min_chars ?? 0}
								initialState={pendingDraft}
								photoTranscriptionEnabled={assignment?.photo_transcription_enabled === true}
								imageReadingEnabled={assignment?.image_reading_enabled === true}
								sessionId={writingSession.id}
								onSubmitted={onDraftBaselineSubmitted}
							/>
						{:else}
							<div class="mb-4 flex flex-wrap items-center justify-end gap-2">
								{#if canImportIntoEditor}
									<EduButton
										size="sm"
										variant="primary"
										class="h-9 whitespace-nowrap"
										disabled={editorLocked}
										on:click={pickImages}
									>
										{$i18n.t('插入图片')}
									</EduButton>
									<EduButton
										size="sm"
										class="h-9 whitespace-nowrap"
										on:click={() => (showImportDialog = true)}
									>
										{$i18n.t('Import from file or images')}
									</EduButton>
								{/if}
								<WordDownloadButton
									class="h-9 whitespace-nowrap"
									sessionId={writingSession.id}
									contentJson={noteJson}
									disabled={editorLocked}
									beforeDownload={async () => {
										if (autoSaveTimer) {
											clearTimeout(autoSaveTimer);
											autoSaveTimer = null;
										}
										await persistDraft('manual', { force: true });
										if (hasUnsavedFailure) throw new Error($i18n.t('Save failed'));
									}}
								/>
							</div>
							<WritingReferenceCheck content={noteJson} />
							<WritingAnchorBar
								{editor}
								{readings}
								chatId={currentChatId}
								readonly={isReadOnly}
								onAddToLedger={addQuoteToLedger}
							/>
							{#if isAssignment}
								<DiscussionLedger
									sessionId={writingSession.id}
									items={discussionLedger}
									readonly={isReadOnly}
									onChange={(next) => (discussionLedger = next)}
									onLocate={locateLedgerSummary}
								/>
							{/if}
							{#if isAssignment}<WritingMaterials
									imageReadingEnabled={assignment?.image_reading_enabled === true}
									sessionId={writingSession.id}
									refresh={materialsRefresh}
								/>{/if}
							<WritingEditor
								sessionId={writingSession.id}
								imageReadingEnabled={assignment?.image_reading_enabled === true}
								onImportFiles={isAssignment ? (files) => importDialog.importFiles(files) : null}
								onExternalContent={(metadata) => {
									pendingSource = {
										sourceType: 'external_paste',
										sourceMessageId: null,
										text: '',
										metadata
									};
								}}
								bind:editor
								bind:value={noteJson}
								editable={!editorLocked}
								json={true}
								placeholder={$i18n.t(
									isAssignment ? 'Write the final assignment here.' : 'Start writing...'
								)}
								className="input-prose min-h-[70vh] [&>.tiptap]:min-h-[inherit]"
								onChange={handleContentChange}
								on:paste={async (event) => {
									const clipboardEvent = event?.detail?.event ?? event;
									const payload =
										clipboardEvent?.clipboardData?.getData(
											'application/x-openwebui-ai-snippet+json'
										) ?? '';
									if (!payload) {
										pendingSource = {
											sourceType: 'external_paste',
											sourceMessageId: null,
											text: ''
										};
										return;
									}
									try {
										const meta = JSON.parse(payload);
										pendingSource = {
											sourceType: meta.sourceType ?? 'ai_pasted',
											sourceMessageId: meta.sourceMessageId ?? null,
											text: meta.text ?? ''
										};
									} catch (error) {
										console.error(error);
									}
								}}
							/>
						{/if}
					</div>
				</div>
			</ReadingLock>
		</div>
	</Chat>

	{#if narrowLayout}
		<div class="pointer-events-none fixed inset-x-0 bottom-4 z-30 flex justify-center px-4">
			<div
				class="pointer-events-auto flex items-center gap-2 rounded-full border border-gray-200 dark:border-gray-800 bg-white/95 dark:bg-gray-850/95 px-3 py-2 shadow-lg backdrop-blur"
			>
				{#if !isReadOnly && !canWithdrawDraft}
					<div
						class="rounded-full bg-stone-100 dark:bg-gray-800 px-3 py-1 text-xs text-gray-600 dark:text-gray-400"
					>
						{saveStatusDisplay}
					</div>
				{/if}
				{@render withdrawDraftButton()}
				<EduButton
					size="sm"
					class={canWithdrawDraft ? 'flex-col !gap-0' : ''}
					on:click={() => {
						showMobileDraft = true;
					}}
				>
					{$i18n.t(isAssignment ? 'Assignment Content' : 'Writing Content')}
					{#if canWithdrawDraft}
						<span class="text-xs font-normal text-gray-500 dark:text-gray-400">
							{saveStatusDisplay}
						</span>
					{/if}
				</EduButton>
				{#if canSubmitAssignment}
					<EduButton
						disabled={editorLocked || needsFirstRead || recoveryBackups.length > 0}
						variant="primary"
						size="sm"
						on:click={() => {
							loadReflectionDraft();
							void openSubmitFlow();
						}}
					>
						{$i18n.t(isSubmitted ? 'Resubmit Assignment' : 'Submit Assignment')}
					</EduButton>
				{/if}
			</div>
		</div>
	{/if}

	{#if showMobileDraft}
		<Modal
			bind:show={showMobileDraft}
			size="full"
			placement="bottom"
			ariaLabel={$i18n.t('Assignment Writing')}
		>
			<div class="flex h-[78dvh] w-full flex-col">
				<div
					class="shrink-0 border-b border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-850 px-5 py-4 {needsDraftBaseline
						? 'max-h-[40%] overflow-y-auto'
						: ''}"
				>
					<div class="flex flex-wrap items-start gap-2">
						<div class="min-w-0 {canWithdrawDraft ? 'basis-full' : 'flex-1'}">
							<div class="text-xs text-gray-500 dark:text-gray-400">
								{$i18n.t(isAssignment ? 'Assignment Writing' : 'Writing')}
							</div>
							<div class="text-sm font-semibold text-gray-900 dark:text-gray-100">
								{isAssignment ? assignment?.title : noteTitle}
							</div>
							{#if isPastDue && !isGraded}
								<p class="mt-1 text-xs text-rose-700 dark:text-rose-300">
									{$i18n.t(
										'You can still write and submit. Your teacher will see a late submission label.'
									)}
								</p>
							{/if}
						</div>
						{@render withdrawDraftButton()}
						{#if canSubmitAssignment}
							<EduButton
								disabled={editorLocked || needsFirstRead || recoveryBackups.length > 0}
								size="sm"
								variant="primary"
								on:click={() => {
									showMobileDraft = false;
									loadReflectionDraft();
									void openSubmitFlow();
								}}
							>
								{$i18n.t(isSubmitted ? 'Resubmit Assignment' : 'Submit Assignment')}
							</EduButton>
						{/if}
						<EduButton
							size="sm"
							on:click={() => {
								showMobileDraft = false;
							}}
						>
							{$i18n.t('返回对话')}
						</EduButton>
					</div>
					{#if lockedDetailsCollapsed}
						<button
							aria-expanded={showLockedDetails}
							type="button"
							class="mt-2 text-xs font-medium text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:underline"
							on:click={() => (showLockedDetails = true)}
						>
							{challengeEnabled
								? $i18n.t('Show assignment requirements and read-through notes')
								: $i18n.t('Show assignment requirements')}
							<span class="ml-1 inline-flex align-middle"
								><DisclosureChevron open={showLockedDetails} /></span
							></button
						>
					{:else}
						<div transition:disclosureSlide>
							{#if isAssignment}
								<AssignmentBrief {assignment} />
								{#if hasRevisionCoaching && !isReadOnly && !isSubmitted && !readingLocked}
									<p class="mt-2 text-xs leading-relaxed text-gray-500">
										{$i18n.t(
											needsFirstRead
												? '初稿已保存。请先完成 AI 初读，再提交作业。'
												: '初稿已保存，还未交作业。你可以边聊边改，完成后点击「提交作业」。'
										)}
									</p>
								{/if}
								<ChallengeChecklist
									detail={challengeDetail}
									onDetailChange={onChallengeDetailChange}
									readonly={isReadOnly}
								/>
							{/if}
							<EduDataNotice {scope} collapsible class="mt-3" />
							{#if isAssignment && isReadOnly}
								<button
									aria-expanded={showLockedDetails}
									type="button"
									class="mt-2 text-xs font-medium text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:underline"
									on:click={() => (showLockedDetails = false)}
								>
									{$i18n.t('Collapse')}
									<span class="ml-1 inline-flex align-middle"
										><DisclosureChevron open={showLockedDetails} /></span
									></button
								>
							{/if}
						</div>
					{/if}
				</div>
				<WritingSaveNotice
					problem={saveProblem}
					{localSafe}
					backups={recoveryBackups}
					busy={saving || readingLocked}
					readonly={isReadOnly}
					chatBlocked={chatSaveBlocked}
					onRetry={retrySave}
					onLogin={loginAgain}
					onCopy={copyDraft}
					onDownload={downloadDraft}
					onRestore={restoreBackup}
					onDiscard={discardBackup}
					onDownloadBackup={(backup) => downloadWritingBackup(backup.data.document)}
					onReload={reloadLatestDraft}
					{canWithdrawDraft}
					onWithdrawDraft={() => (showWithdrawDraftConfirm = true)}
				/>
				<ReadingLock
					locked={readingLocked}
					stuck={readingStuck}
					onReread={rereadReading}
					onRefresh={refreshReadingState}
					startedAt={readingStartedAt}
					onCancel={readingCancelable ? cancelReading : null}
				>
					<div
						class="min-h-0 flex-1 overflow-y-auto px-5 py-5 {needsDraftBaseline
							? 'flex flex-col !overflow-hidden'
							: ''}"
					>
						{#if isAssignment && review}
							<ReviewResultCard {review} assignment={review} onRevise={null} />
						{/if}
						{#if showComposition}
							<WritingComposition {sourceRuns} {clarificationAnsweredCount} />
						{/if}
						{#if needsDraftBaseline}
							<DraftBaselineStep
								minChars={assignment?.draft_min_chars ?? 0}
								initialState={pendingDraft}
								photoTranscriptionEnabled={assignment?.photo_transcription_enabled === true}
								imageReadingEnabled={assignment?.image_reading_enabled === true}
								sessionId={writingSession.id}
								onSubmitted={onDraftBaselineSubmitted}
							/>
						{:else}
							<div class="mb-4 flex flex-wrap items-center justify-end gap-2">
								{#if canImportIntoEditor}
									<EduButton
										size="sm"
										variant="primary"
										class="h-9 whitespace-nowrap"
										disabled={editorLocked}
										on:click={pickImages}
									>
										{$i18n.t('插入图片')}
									</EduButton>
									<EduButton
										size="sm"
										class="h-9 whitespace-nowrap"
										on:click={() => (showImportDialog = true)}
									>
										{$i18n.t('Import from file or images')}
									</EduButton>
								{/if}
								<WordDownloadButton
									class="h-9 whitespace-nowrap"
									sessionId={writingSession.id}
									contentJson={noteJson}
									disabled={editorLocked}
									beforeDownload={async () => {
										if (autoSaveTimer) {
											clearTimeout(autoSaveTimer);
											autoSaveTimer = null;
										}
										await persistDraft('manual', { force: true });
										if (hasUnsavedFailure) throw new Error($i18n.t('Save failed'));
									}}
								/>
							</div>
							<WritingReferenceCheck content={noteJson} />
							<WritingAnchorBar
								{editor}
								{readings}
								chatId={currentChatId}
								readonly={isReadOnly}
								onAddToLedger={addQuoteToLedger}
							/>
							{#if isAssignment}
								<DiscussionLedger
									sessionId={writingSession.id}
									items={discussionLedger}
									readonly={isReadOnly}
									onChange={(next) => (discussionLedger = next)}
									onLocate={locateLedgerSummary}
								/>
							{/if}
							{#if isAssignment}<WritingMaterials
									imageReadingEnabled={assignment?.image_reading_enabled === true}
									sessionId={writingSession.id}
									refresh={materialsRefresh}
								/>{/if}
							<WritingEditor
								sessionId={writingSession.id}
								imageReadingEnabled={assignment?.image_reading_enabled === true}
								onImportFiles={isAssignment ? (files) => importDialog.importFiles(files) : null}
								onExternalContent={(metadata) => {
									pendingSource = {
										sourceType: 'external_paste',
										sourceMessageId: null,
										text: '',
										metadata
									};
								}}
								bind:editor
								bind:value={noteJson}
								editable={!editorLocked}
								json={true}
								placeholder={$i18n.t(
									isAssignment ? 'Write the final assignment here.' : 'Start writing...'
								)}
								className="input-prose min-h-[60vh] [&>.tiptap]:min-h-[inherit]"
								onChange={handleContentChange}
								on:paste={async (event) => {
									const clipboardEvent = event?.detail?.event ?? event;
									const payload =
										clipboardEvent?.clipboardData?.getData(
											'application/x-openwebui-ai-snippet+json'
										) ?? '';
									if (!payload) {
										pendingSource = {
											sourceType: 'external_paste',
											sourceMessageId: null,
											text: ''
										};
										return;
									}
									try {
										const meta = JSON.parse(payload);
										pendingSource = {
											sourceType: meta.sourceType ?? 'ai_pasted',
											sourceMessageId: meta.sourceMessageId ?? null,
											text: meta.text ?? ''
										};
									} catch (error) {
										console.error(error);
									}
								}}
							/>
						{/if}
					</div>
				</ReadingLock>
			</div>
		</Modal>
	{/if}

	<input
		bind:this={imageInput}
		type="file"
		accept={IMAGE_ACCEPT}
		multiple
		class="hidden"
		data-testid="writing-insert-image-input"
		on:change={onImagesPicked}
	/>

	{#if canImportIntoEditor && writingSession}
		<EditorImportDialog
			bind:this={importDialog}
			photoTranscriptionEnabled={assignment?.photo_transcription_enabled === true}
			imageReadingEnabled={assignment?.image_reading_enabled === true}
			bind:show={showImportDialog}
			sessionId={writingSession.id}
			hasContent={noteJson ? hasDocumentContent(noteJson) : Boolean(noteText.trim())}
			onInsert={insertImportedText}
		/>
	{/if}

	{#if isAssignment && assignment}
		<SubmissionHistoryModal bind:show={showSubmissionHistory} {assignment} />
		<ConfirmDialog
			variant="danger"
			bind:show={showWithdrawDraftConfirm}
			title={$i18n.t('Withdraw first draft and start over')}
			cancelLabel={$i18n.t('Keep editing')}
			confirmLabel={$i18n.t('Confirm withdrawal')}
			onConfirm={withdrawDraft}
		>
			<p class="font-semibold">
				{$i18n.t(
					'Withdrawing means starting this assignment from scratch and permanently losing all your progress.'
				)}
			</p>
			<ul class="mt-3 list-disc space-y-1 ps-5">
				<li>{$i18n.t('Your confirmed first draft and current text')}</li>
				<li>{$i18n.t('All edits and saved versions')}</li>
				<li>{$i18n.t('AI reading feedback and the entire conversation')}</li>
			</ul>
		</ConfirmDialog>
	{/if}

	{#if isAssignment && showChallenge && assignment}
		<ChallengeDialog
			{assignment}
			writingSessionId={writingSession?.id ?? ''}
			modelId={selectedModelId}
			detail={challengeDetail}
			onDetailChange={onChallengeDetailChange}
			onBackToRevise={closeChallengeAndRevise}
			onContinue={closeChallengeAndSubmit}
		/>
	{/if}

	{#if isAssignment && showSubmitModal}
		<Modal
			bind:show={showSubmitModal}
			size="md"
			busy={isSubmitting}
			title={$i18n.t(
				reflectionQuestions.length ? 'Reflection Before Submitting Assignment' : '确认提交作业'
			)}
			description={$i18n.t(
				reflectionQuestions.length
					? '请核对反思题并确认提交；选答题可以留空。'
					: '核对正文后即可提交。'
			)}
		>
			{#if sameAsDraft}
				<!-- 只是提醒，不拦提交：学生可能真的认为初稿不用改，理由写在清单里由老师判断。 -->
				<div
					class="mb-3 rounded-xl bg-gray-50 px-3 py-2 text-xs text-gray-600 dark:bg-gray-800 dark:text-gray-300"
				>
					{$i18n.t(
						'Your text is still exactly the same as the first draft you submitted. You can still submit; your teacher will see this.'
					)}
				</div>
			{/if}

			{#if isPastDue}
				<p
					class="mb-4 rounded-xl bg-rose-50 p-3 text-sm text-rose-700 dark:bg-rose-950/40 dark:text-rose-300"
					role="status"
				>
					{$i18n.t(
						'This submission is past the deadline and will be marked as late for your teacher.'
					)}
				</p>
			{/if}
			<ReflectionAnswerForm
				questions={reflectionQuestions}
				askAiUsage={asksAiUsage}
				bind:aiUsage
				bind:drafts={reflectionDrafts}
				onChange={saveReflectionDraft}
			/>
			<svelte:fragment slot="footer">
				<EduButton
					disabled={isSubmitting}
					on:click={() => {
						showSubmitModal = false;
					}}
				>
					{$i18n.t('Cancel')}
				</EduButton>
				<EduButton
					variant="primary"
					class="flex items-center gap-2 disabled:cursor-not-allowed"
					disabled={isSubmitting || editorLocked || needsFirstRead}
					on:click={submit}
				>
					{#if isSubmitting}
						<Spinner className="size-4" />
						{$i18n.t('Submitting...')}
					{:else}
						{$i18n.t('Submit Assignment')}
					{/if}
				</EduButton>
			</svelte:fragment>
		</Modal>
	{/if}
{:else if loadError}
	<div class="mx-auto max-w-3xl px-4 py-16">
		<EduStateCard tone="error">{loadError}</EduStateCard>
	</div>
{:else}
	<div class="flex h-full w-full items-center justify-center" role="status">
		<Spinner className="size-5" />
		<span class="sr-only">{$i18n.t('Loading...')}</span>
	</div>
{/if}
