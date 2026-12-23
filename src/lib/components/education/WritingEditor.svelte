<script lang="ts">
	import { getContext, createEventDispatcher } from 'svelte';
	import { toast } from 'svelte-sonner';
	import DOMPurify from 'dompurify';
	import { get } from 'svelte/store';
	import RichTextInput from '$lib/components/common/RichTextInput.svelte';
	import { writingExtensions } from './writing-document-extensions';
	import { documentText, textDocument, type WritingNode } from '$lib/utils/writing-document';
	import { prepareWritingPaste, safeWritingLink } from '$lib/utils/writing-paste';
	export let editor: any = null;
	export let value: WritingNode = textDocument('');
	export let sessionId = '';
	export let imageReadingEnabled = false;
	export let fetchAsset: ((materialId: string, asset: string) => Promise<Blob>) | undefined =
		undefined;
	export let hideRecognitionControls = false;
	export let onChange = (_content: any) => {};
	export let onExternalContent = (_metadata: Record<string, string>) => {};
	export let onImportFiles:
		| ((files: File[], source: 'paste' | 'drop') => Promise<void> | void)
		| null = null;
	const i18n: any = getContext('i18n');
	const dispatch = createEventDispatcher();
	const t = (key: string, options?: Record<string, unknown>) => (get(i18n) as any).t(key, options);
	const extensions = writingExtensions({
		t,
		sessionId: () => sessionId,
		imageReading: () => imageReadingEnabled,
		fetchAsset,
		hideRecognitionControls,
		onTranscription: (metadata) =>
			onExternalContent({ ...metadata, import_kind: 'image_transcription' }),
		onMarkdownPaste: () => toast.info(t('已按 Markdown 格式粘贴，标题、列表等已转为正文格式。'))
	});
	let formulaOpen = false;
	let formulaLatex = '';
	function insertFormula(kind: 'mathInline' | 'mathBlock') {
		const latex = formulaLatex.trim();
		if (!latex) {
			toast.error(t('公式不能为空。'));
			return;
		}
		if (!editor?.isEditable) return;
		try {
			editor.chain().focus().insertContent({ type: kind, attrs: { latex } }).run();
		} catch {
			// 代码块等位置不允许公式节点，ProseMirror 会抛 ReplaceError；给温和提示而不是报错。
			toast.info(t('当前位置不能插入公式，请先把光标移到正文段落里。'));
			return;
		}
		formulaLatex = '';
		formulaOpen = false;
	}
	function importFiles(files: File[], source: 'paste' | 'drop') {
		if (!editor?.isEditable) return;
		if (!onImportFiles) {
			toast.error(t('此处不支持文件导入。'));
			return;
		}
		void Promise.resolve(onImportFiles(files, source)).catch(() =>
			toast.error(t('导入失败，请重试。'))
		);
	}
	function transformPastedHTML(html: string) {
		const prepared = prepareWritingPaste(html);
		if (prepared.simplified) {
			toast.info(t('粘贴文字已保留，无法保存的对齐格式或文档内链接已简化。'));
		}
		// Keep ProseMirror's clipboard slice parsing, selection mapping and history.
		// insertContent preserves HTML source whitespace as literal document content.
		return /<img\b/i.test(html) && !html.includes('data-writing-image')
			? DOMPurify.sanitize(prepared.html, { FORBID_TAGS: ['img', 'script', 'style'] })
			: prepared.html;
	}
	function paste(event: CustomEvent) {
		const original = event.detail?.event ?? event;
		const clipboard = original.clipboardData;
		const files = Array.from(clipboard?.files ?? []) as File[];
		if (!files.length) {
			for (const item of Array.from(clipboard?.items ?? []) as DataTransferItem[]) {
				const file = item.getAsFile?.();
				if (file) files.push(file);
			}
		}
		if (files.length) {
			original.preventDefault();
			const html = clipboard?.getData('text/html') ?? '';
			if (
				html &&
				new DOMParser()
					.parseFromString(
						DOMPurify.sanitize(html, { FORBID_TAGS: ['img', 'script', 'style'] }),
						'text/html'
					)
					.body.textContent?.trim()
			) {
				toast.info(t('剪贴板文件先按文件导入；完整图文请上传原文档。'));
			}
			importFiles(files, 'paste');
			return;
		}
		const html = clipboard?.getData('text/html') ?? '';
		if (/<img\b/i.test(html) && !html.includes('data-writing-image')) {
			const sanitized = DOMPurify.sanitize(html, { FORBID_TAGS: ['img', 'script', 'style'] });
			toast.info(t('粘贴中的图片未导入，请上传原文件保留图文。'));
			if (!new DOMParser().parseFromString(sanitized, 'text/html').body.textContent?.trim()) {
				original.preventDefault();
				return;
			}
		}
		if (
			clipboard?.getData('text/plain') ||
			(html &&
				new DOMParser()
					.parseFromString(DOMPurify.sanitize(html), 'text/html')
					.body.textContent?.trim())
		)
			dispatch('paste', event.detail);
	}
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
	class="writing-editor min-w-0"
	on:dragover={(event) => {
		if (event.dataTransfer?.types.includes('Files')) event.preventDefault();
	}}
	on:drop={(event) => {
		const files = Array.from(event.dataTransfer?.files ?? []);
		if (files.length) {
			event.preventDefault();
			event.stopPropagation();
			importFiles(files, 'drop');
		}
	}}
>
	<div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
		<button
			type="button"
			class="rounded px-2 py-1 text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800"
			disabled={!editor?.isEditable}
			on:click={() => (formulaOpen = !formulaOpen)}>{t('插入公式')}</button
		>
		{#if formulaOpen}
			<div class="w-full rounded border border-gray-200 p-2 dark:border-gray-700">
				<textarea
					bind:value={formulaLatex}
					class="min-h-16 w-full rounded border bg-transparent p-2 font-mono text-sm"
					maxlength="4096"
					aria-label={t('编辑公式（LaTeX）')}
					placeholder={t('输入 LaTeX，例如 E = mc^2')}
				></textarea>
				<div class="mt-2 flex flex-wrap gap-2">
					<button
						type="button"
						class="rounded px-2 py-1 text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800"
						on:click={() => insertFormula('mathInline')}>{t('插入行内公式')}</button
					>
					<button
						type="button"
						class="rounded px-2 py-1 text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800"
						on:click={() => insertFormula('mathBlock')}>{t('插入独立公式')}</button
					>
					<button
						type="button"
						class="rounded px-2 py-1 text-gray-500 hover:bg-gray-100 dark:text-gray-400 dark:hover:bg-gray-800"
						on:click={() => {
							formulaOpen = false;
							formulaLatex = '';
						}}>{t('取消')}</button
					>
				</div>
			</div>
		{/if}
	</div>
	<RichTextInput
		{...$$restProps}
		bind:editor
		bind:value
		json={true}
		link={true}
		linkOptions={{ isAllowedUri: safeWritingLink }}
		{transformPastedHTML}
		showFloatingToolbar={false}
		selectTemplates={false}
		additionalExtensions={extensions}
		onChange={(content) =>
			onChange({ ...content, text: documentText(content.json), md: documentText(content.json) })}
		on:paste={paste}
	/>
</div>
