<script lang="ts">
	import { createEventDispatcher, getContext } from 'svelte';
	import {
		extractTrialSample,
		getTrialMaterialAsset,
		importTrialSample,
		type AiCandidate,
		type TrialModelOption
	} from '$lib/apis/education/teaching';
	import {
		documentText,
		textDocument,
		writingReferences,
		type WritingNode
	} from '$lib/utils/writing-document';
	import EduBadge from '../EduBadge.svelte';
	import WritingEditor from '../WritingEditor.svelte';
	import { RW_BTN_PRIMARY, RW_BTN_SECONDARY, RW_PAPER_SHEET } from '../authoring-styles';
	import { explainTrialError, nonWhitespaceChars } from './trial-helpers';

	const i18n = getContext('i18n');
	const dispatch = createEventDispatcher<{
		start: void;
		restoreBaseline: void;
	}>();

	export let workbenchId = '';
	export let sample = '';
	export let sampleJson: WritingNode | null = null;
	export let sampleMaterialIds: string[] = [];
	export let baseline: string | null = null;
	export let baselineJson: WritingNode | null = null;
	export let imageReadingEnabled = true;
	export let models: TrialModelOption[] = [];
	export let candidates: AiCandidate[] = [];
	export let draftMinChars = 0;
	export let started = false;
	export let busy = false;
	export let saving = false;
	export let hasSourceBranch = false;
	export let startLabel = '';

	let fileInput: HTMLInputElement;
	let importing = false;
	let importError = '';
	let importNotice = '';
	let editor: any = null;
	let editorDoc: WritingNode = sampleJson ?? textDocument(sample);
	let lastSyncedKey = '';

	$: externalKey = JSON.stringify([sample, sampleJson ?? null]);
	$: if (externalKey !== lastSyncedKey) {
		lastSyncedKey = externalKey;
		editorDoc = sampleJson ?? textDocument(sample);
	}

	$: refs = writingReferences(editorDoc);
	$: imageCount = refs.filter((node) => node.type === 'writingImage').length;
	$: chartCount = refs.filter(
		(node) =>
			node.type === 'writingPlaceholder' &&
			String(node.attrs?.label ?? '').includes('Word 图表')
	).length;
	$: charCount = nonWhitespaceChars(sample);
	$: minRequired = draftMinChars > 0 ? draftMinChars : imageCount > 0 ? 0 : 1;
	$: meetsMin = charCount >= minRequired;
	$: deltaFromBaseline = baseline !== null ? charCount - nonWhitespaceChars(baseline) : 0;
	$: modifiedFromBaseline =
		baseline !== null &&
		(sample !== baseline ||
			(baselineJson !== null && JSON.stringify(editorDoc) !== JSON.stringify(baselineJson)));
	$: canStart =
		!busy && !saving && !importing && (hasSourceBranch || (meetsMin && (charCount > 0 || imageCount > 0)));

	$: activeCapabilities = candidates.map((c) => models.find((m) => m.id === c.model_id)?.capabilities ?? {});
	$: hasAnyVision =
		activeCapabilities.length === 0 || activeCapabilities.some((cap) => cap.vision !== false);
	$: hasAnyPdfInput = activeCapabilities.some((cap) => cap.pdf_input === true);

	async function importFile(file: File, appendImages = false) {
		importing = true;
		importError = '';
		importNotice = '';
		try {
			if (!workbenchId) {
				const extracted = await extractTrialSample(file);
				const doc = textDocument(extracted.text);
				lastSyncedKey = JSON.stringify([extracted.text, doc]);
				sample = extracted.text;
				sampleJson = doc;
				editorDoc = doc;
				importNotice = $i18n.t('已导入「{{name}}」（{{chars}} 字）', {
					name: extracted.filename,
					chars: extracted.chars
				});
				return;
			}

			const imported = await importTrialSample(workbenchId, file);
			const isImageFile = /\.(png|jpe?g|webp)$/i.test(imported.filename);
			let nextDoc: WritingNode;
			if (appendImages && isImageFile && (charCount > 0 || imageCount > 0)) {
				nextDoc = {
					type: 'doc',
					content: [...(editorDoc.content ?? []), ...(imported.content_json.content ?? [])]
				};
				sampleMaterialIds = [...new Set([...sampleMaterialIds, imported.material.id])];
			} else {
				nextDoc = imported.content_json;
				sampleMaterialIds = [imported.material.id];
			}
			const nextText = documentText(nextDoc);
			lastSyncedKey = JSON.stringify([nextText, nextDoc]);
			editorDoc = nextDoc;
			sampleJson = nextDoc;
			sample = nextText;

			const parts = [
				$i18n.t('已导入「{{name}}」（{{chars}} 字', {
					name: imported.filename,
					chars: imported.chars
				})
			];
			if (imported.image_count > 0) {
				parts.push($i18n.t('、{{count}} 张图片', { count: imported.image_count }));
			}
			if (imported.has_charts) {
				parts.push($i18n.t('、含 Word 图表数据'));
			}
			parts.push('）');
			if (imported.has_native_pdf && hasAnyPdfInput && imageReadingEnabled) {
				parts.push($i18n.t('，未改稿前将直传原始 PDF 给支持原生 PDF 的模型'));
			}
			importNotice = parts.join('');
		} catch (error) {
			importError = explainTrialError(error);
		} finally {
			importing = false;
		}
	}

	async function handleFileChange(event: Event) {
		const target = event.currentTarget as HTMLInputElement;
		const file = target.files?.[0];
		target.value = '';
		if (!file) return;
		await importFile(file, false);
	}
</script>

<div class="flex h-full min-h-0 flex-col bg-[#FAF8F4] dark:bg-gray-900/60">
	<!-- 样稿头部 -->
	<div
		class="flex flex-wrap items-center justify-between gap-2 border-b border-[#DCE2E9] bg-white px-4 py-2.5 dark:border-gray-800 dark:bg-gray-900"
	>
		<div class="flex flex-wrap items-center gap-2">
			<h3 class="text-sm font-semibold text-[#253448] dark:text-gray-100">
				{$i18n.t('模拟学生样稿')}
			</h3>
			<EduBadge tone={meetsMin ? 'gray' : 'amber'} soft>
				{charCount}
				{$i18n.t('字')}
				{#if draftMinChars > 0}
					/ {$i18n.t('至少 {{count}} 字', { count: draftMinChars })}
				{/if}
			</EduBadge>
			{#if imageCount > 0}
				<EduBadge tone={imageReadingEnabled && hasAnyVision ? 'sky' : 'gray'} soft>
					{imageCount} {$i18n.t('张图')}
					·
					{#if !imageReadingEnabled}
						{$i18n.t('仅传文字')}
					{:else if hasAnyVision}
						{$i18n.t('多模态直读')}
					{:else}
						{$i18n.t('当前模型无视觉能力')}
					{/if}
				</EduBadge>
			{/if}
			{#if chartCount > 0}
				<EduBadge tone="sky" soft>{chartCount} {$i18n.t('个图表已提数据')}</EduBadge>
			{/if}
			{#if started && modifiedFromBaseline}
				<EduBadge tone="sky" soft>
					{$i18n.t('已相对初稿修改')}
					{deltaFromBaseline === 0
						? ''
						: deltaFromBaseline > 0
							? ` +${deltaFromBaseline}`
							: ` ${deltaFromBaseline}`}
				</EduBadge>
			{/if}
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<input
				bind:this={fileInput}
				type="file"
				accept=".txt,.md,.docx,.doc,.pdf,.png,.jpg,.jpeg,.webp"
				class="hidden"
				on:change={handleFileChange}
			/>
			<button
				type="button"
				class={RW_BTN_SECONDARY}
				disabled={importing || busy}
				on:click={() => fileInput?.click()}
			>
				{importing ? $i18n.t('正在导入…') : $i18n.t('导入文档 / 图片')}
			</button>
			{#if started && modifiedFromBaseline}
				<button
					type="button"
					class={RW_BTN_SECONDARY}
					disabled={busy}
					on:click={() => dispatch('restoreBaseline')}
				>
					{$i18n.t('恢复本轮初稿')}
				</button>
			{/if}
		</div>
	</div>

	{#if importError}
		<div
			role="alert"
			class="border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
		>
			{importError}
		</div>
	{:else if importNotice}
		<div
			role="status"
			class="border-b border-emerald-200 bg-emerald-50/70 px-4 py-2 text-xs text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-300"
		>
			{importNotice}
		</div>
	{/if}

	<!-- 纸感图文编辑画布 -->
	<div class="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
		<div class="mx-auto flex min-h-[280px] max-w-[46rem] flex-col p-5 {RW_PAPER_SHEET}">
			<WritingEditor
				bind:editor
				bind:value={editorDoc}
				sessionId={workbenchId}
				{imageReadingEnabled}
				fetchAsset={getTrialMaterialAsset}
				hideRecognitionControls={true}
				editable={!busy && !importing}
				className="input-prose min-h-[240px] text-[15px] leading-[1.85]"
				placeholder={$i18n.t(
					'在此粘贴一篇真实学生初稿，或点击右上角「导入文档 / 图片」支持 Word / PDF / 图片 / TXT。初读完成后，可直接在此修改正文来测试 AI 复看效果。'
				)}
				onImportFiles={async (files) => {
					for (const file of files) {
						await importFile(file, true);
					}
				}}
				onChange={(content) => {
					if (content.docChanged && !content.programmatic && !busy) {
						const nextText = documentText(content.json);
						lastSyncedKey = JSON.stringify([nextText, content.json]);
						editorDoc = content.json;
						sampleJson = content.json;
						sample = nextText;
					}
				}}
			/>
		</div>
	</div>

	<!-- 底部状态/启动栏 -->
	<div class="border-t border-[#DCE2E9] bg-white px-4 py-3 dark:border-gray-800 dark:bg-gray-900">
		{#if !meetsMin && !hasSourceBranch}
			<p class="mb-2 text-xs text-amber-700 dark:text-amber-400">
				{#if charCount === 0 && imageCount === 0}
					{$i18n.t('请先粘贴或导入一篇学生样稿，再开始试教。')}
				{:else}
					{$i18n.t('当前样稿不足最低字数要求，还差 {{diff}} 字。', {
						diff: Math.max(0, minRequired - charCount)
					})}
				{/if}
			</p>
		{/if}

		{#if !started || hasSourceBranch}
			<button
				type="button"
				disabled={!canStart}
				on:click={() => dispatch('start')}
				class="w-full {RW_BTN_PRIMARY}"
			>
				{startLabel || $i18n.t(hasSourceBranch ? '从所选节点开始新测试' : '确认样稿并开始 AI 初读')}
			</button>
		{:else}
			<p class="text-xs text-[#647084] dark:text-gray-400">
				{$i18n.t('初读已完成。直接修改上方样稿后，在左侧点击发送即可模拟学生“改稿复看”。')}
			</p>
		{/if}
	</div>
</div>
