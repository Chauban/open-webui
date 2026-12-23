import { Extension, Mark, Node, mergeAttributes } from '@tiptap/core';
import { renderToString as katexRenderToString } from 'katex';
import 'katex/dist/katex.min.css';
import DOMPurify from 'dompurify';
import { DOMParser as ProseMirrorDOMParser, Fragment, Slice } from 'prosemirror-model';
import type { ResolvedPos } from 'prosemirror-model';
import type { EditorProps } from 'prosemirror-view';
import { AllSelection, Plugin, PluginKey } from 'prosemirror-state';
import { Decoration, DecorationSet } from 'prosemirror-view';
import {
	extractImportImages,
	getWritingMaterialAsset,
	readWritingImage
} from '$lib/apis/education';
import { textDocument } from '$lib/utils/writing-document';
import { writingAlignment } from '$lib/utils/writing-paste';
import { captionHasFigurePrefix } from '$lib/utils/writing-references';
import { writingMarkdownHtml } from '$lib/utils/writing-markdown';
import { findQuoteRange } from '$lib/utils/writing-anchor';

type Options = {
	t: (key: string, options?: Record<string, unknown>) => string;
	sessionId: () => string;
	submissionId?: () => string | null;
	imageReading: () => boolean;
	fetchAsset?: (materialId: string, asset: string) => Promise<Blob>;
	hideRecognitionControls?: boolean;
	onTranscription?: (metadata: Record<string, string>) => void;
	onMarkdownPaste?: () => void;
};

const buttonClass =
	'rounded px-2 py-1 text-xs text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800 focus-visible:outline';

export const writingClipboardKey = new PluginKey('writingClipboard');
export const writingMarkdownPasteKey = new PluginKey('writingMarkdownPaste');
export const writingAnchorHighlightKey = new PluginKey<DecorationSet>('writingAnchorHighlight');

/**
 * 公式渲染：KaTeX 关闭 trust（不执行 \\href、\\url 等可注入命令）且不抛错，
 * 输出再过一遍 DOMPurify，恶意 LaTeX 不可能变成可执行标记。
 */
export const renderFormulaHtml = (latex: string, displayMode: boolean): string =>
	DOMPurify.sanitize(
		katexRenderToString(latex ?? '', {
			displayMode,
			throwOnError: false,
			trust: false,
			strict: 'ignore'
		})
	);

export type AnchorHighlightRange = { from: number; to: number };

const anchorStyleId = 'writing-anchor-highlight-style';
const ensureAnchorStyle = () => {
	if (typeof document === 'undefined' || document.getElementById(anchorStyleId)) return;
	const style = document.createElement('style');
	style.id = anchorStyleId;
	style.textContent =
		'.writing-anchor-highlight{background-color:rgba(250,204,21,.45);border-radius:2px;animation:writing-anchor-fade 3.2s ease-out forwards}' +
		'@keyframes writing-anchor-fade{0%{background-color:rgba(250,204,21,.65)}70%{background-color:rgba(250,204,21,.45)}100%{background-color:rgba(250,204,21,0)}}';
	document.head.append(style);
};

/** 视图层高亮：只写插件状态，绝不改文档内容，因此不会触发保存或编辑留痕。 */
export const setAnchorHighlight = (editor: any, range: AnchorHighlightRange) => {
	if (!editor?.view || range.from >= range.to) return false;
	ensureAnchorStyle();
	const decorations = DecorationSet.create(editor.state.doc, [
		Decoration.inline(range.from, range.to, { class: 'writing-anchor-highlight' })
	]);
	editor.view.dispatch(
		editor.state.tr.setMeta(writingAnchorHighlightKey, decorations).setMeta('addToHistory', false)
	);
	return true;
};

/** 高亮保留时长：锚点条与台账「定位原文」共用同一个计时器。 */
export const HIGHLIGHT_MS = 4000;

const highlightTimers = new WeakMap<object, ReturnType<typeof setTimeout>>();

/** 清掉该编辑器上挂着的自动清除定时器；没有定时器时什么都不做。 */
export const clearAnchorHighlightTimer = (editor: any) => {
	if (!editor) return;
	const timer = highlightTimers.get(editor);
	if (timer === undefined) return;
	clearTimeout(timer);
	highlightTimers.delete(editor);
};

/**
 * 在当前正文里定位原句并高亮；找不到（学生已改写）时返回 false。
 * 定时器按 editor 实例收口在这里：先清旧再设新，锚点条与台账互不误清对方的高亮。
 */
export const highlightQuote = (editor: any, quote: string): boolean => {
	const range = findQuoteRange(editor?.state?.doc, quote);
	if (!range || !setAnchorHighlight(editor, range)) return false;
	editor.view.dom
		.querySelector?.('.writing-anchor-highlight')
		?.scrollIntoView?.({ block: 'center' });
	clearAnchorHighlightTimer(editor);
	highlightTimers.set(
		editor,
		setTimeout(() => {
			highlightTimers.delete(editor);
			clearAnchorHighlight(editor);
		}, HIGHLIGHT_MS)
	);
	return true;
};

export const clearAnchorHighlight = (editor: any) => {
	clearAnchorHighlightTimer(editor);
	if (!editor?.view) return;
	editor.view.dispatch(
		editor.state.tr.setMeta(writingAnchorHighlightKey, null).setMeta('addToHistory', false)
	);
};

const storedAttributes = (defaults: Record<string, unknown>) =>
	Object.fromEntries(
		Object.entries(defaults).map(([key, value]) => [
			key,
			{
				default: value,
				parseHTML: (element: HTMLElement) => {
					try {
						return JSON.parse(element.getAttribute('data-writing-attrs') ?? '{}')[key] ?? value;
					} catch {
						return value;
					}
				},
				renderHTML: () => ({})
			}
		])
	);

function showImage(src: string, label: string, t: Options['t']) {
	const dialog = document.createElement('dialog');
	dialog.className = 'max-w-[95vw] max-h-[95vh] rounded-xl bg-white p-3 dark:bg-gray-900';
	const close = document.createElement('button');
	close.textContent = t('Close');
	close.className = buttonClass;
	close.onclick = () => dialog.close();
	const img = document.createElement('img');
	img.src = src;
	img.alt = label;
	img.className = 'max-h-[85vh] max-w-full object-contain';
	dialog.append(close, img);
	dialog.onclose = () => dialog.remove();
	document.body.append(dialog);
	dialog.showModal();
	return dialog;
}

export function writingAssetView(
	root: HTMLElement,
	options: { submissionId?: string | null; t: Options['t'] }
) {
	let stopped = false;
	const urls: string[] = [];
	const dialogs: HTMLDialogElement[] = [];
	for (const reading of root.querySelectorAll<HTMLElement>('[data-reading-kind]')) {
		reading.querySelector('summary')!.textContent = options.t(
			reading.dataset.readingKind === 'native' ? '查看文字层' : '查看识别文字'
		);
	}
	for (const note of root.querySelectorAll<HTMLButtonElement>('[data-writing-note]')) {
		note.setAttribute('aria-label', `${options.t('脚注／注释')} ${note.textContent}`);
		note.onclick = () => {
			const dialog = document.createElement('dialog');
			dialog.className = 'w-[min(90vw,32rem)] rounded-xl bg-white p-5 dark:bg-gray-900';
			const text = document.createElement('p');
			text.className = 'whitespace-pre-wrap break-words';
			text.textContent = note.dataset.writingNote ?? '';
			const close = document.createElement('button');
			close.className = buttonClass;
			close.textContent = options.t('Close');
			close.onclick = () => dialog.close();
			dialog.append(text, close);
			dialog.onclose = () => dialog.remove();
			document.body.append(dialog);
			dialogs.push(dialog);
			dialog.showModal();
		};
	}
	for (const figure of root.querySelectorAll<HTMLElement>('[data-writing-image]')) {
		const img = figure.querySelector('img')!;
		getWritingMaterialAsset(
			localStorage.token,
			figure.dataset.materialId!,
			`${figure.dataset.blockId}.jpg`,
			options.submissionId
		)
			.then((blob) => {
				if (stopped) return;
				const url = URL.createObjectURL(blob);
				urls.push(url);
				img.src = url;
				img.onclick = () => {
					dialogs.push(showImage(url, img.alt, options.t));
				};
				img.tabIndex = 0;
				img.onkeydown = (event) => {
					if (event.key === 'Enter') dialogs.push(showImage(url, img.alt, options.t));
				};
			})
			.catch(() => {
				if (!stopped) img.alt = options.t('图片加载失败，请重新打开稿件。');
			});
	}
	return {
		destroy() {
			stopped = true;
			urls.forEach((url) => URL.revokeObjectURL(url));
			dialogs.forEach((dialog) => dialog.remove());
		}
	};
}

const BLOCK_FORMULA = /^\s*\$\$([\s\S]+?)\$\$\s*$/;
// Pandoc 口径：开 $ 后不能是空白，闭合 $ 前不能是空白，闭合 $ 后不能紧跟数字或字母。
// 这样 `价格 $5 和 $10`、`costs $3 to $8` 这类两个金额不会被误判成公式，单字符 `$x$` 仍然转换。
const INLINE_FORMULA = /\$([^$\s](?:[^$\n]*?[^$\s])?)\$(?![0-9A-Za-z])/g;

/**
 * Markdown 粘贴里的公式按需转成公式节点：整段 `$$…$$` 变独立公式，
 * 句中的 `$…$` 变行内公式；代码块里的 $ 保持原样。
 */
export const convertMarkdownFormulas = (body: HTMLElement): void => {
	const owner = body.ownerDocument;
	for (const block of Array.from(body.querySelectorAll('p, div'))) {
		if (block.querySelector('code, pre') || block.children.length > 0) continue;
		const match = BLOCK_FORMULA.exec(block.textContent ?? '');
		if (!match) continue;
		const latex = match[1].trim();
		if (!latex) continue;
		const formula = owner.createElement('div');
		formula.setAttribute('data-math-block', '');
		formula.setAttribute('data-latex', latex);
		formula.textContent = latex;
		block.replaceWith(formula);
	}
	const walker = owner.createTreeWalker(body, 4);
	const texts: Text[] = [];
	while (walker.nextNode()) texts.push(walker.currentNode as Text);
	for (const text of texts) {
		const value = text.nodeValue ?? '';
		if (!value.includes('$')) continue;
		if (text.parentElement?.closest('code, pre, [data-math-block], [data-math-inline]')) continue;
		const fragment = owner.createDocumentFragment();
		let cursor = 0;
		for (const match of value.matchAll(INLINE_FORMULA)) {
			const index = match.index ?? 0;
			const latex = match[1].trim();
			if (!latex) continue;
			if (index > cursor) fragment.append(owner.createTextNode(value.slice(cursor, index)));
			const formula = owner.createElement('span');
			formula.setAttribute('data-math-inline', '');
			formula.setAttribute('data-latex', latex);
			formula.textContent = latex;
			fragment.append(formula);
			cursor = index + match[0].length;
		}
		if (cursor === 0) continue;
		if (cursor < value.length) fragment.append(owner.createTextNode(value.slice(cursor)));
		text.replaceWith(fragment);
	}
};

export function writingExtensions(options: Options) {
	const t = options.t;
	const image = Node.create({
		name: 'writingImage',
		group: 'block',
		content: 'inline*',
		draggable: true,
		addAttributes: () =>
			storedAttributes({
				materialId: '',
				blockId: '',
				width: 100,
				alt: '',
				transcription: '',
				transcriptionEdited: false,
				nativeText: '',
				nativeTextEdited: false,
				readStatus: '',
				readDetail: ''
			}),
		parseHTML: () => [{ tag: 'figure[data-writing-image]' }],
		renderHTML: ({ node }) => [
			'figure',
			{
				'data-writing-attrs': JSON.stringify(node.attrs),
				'data-writing-image': '',
				'data-material-id': node.attrs.materialId,
				'data-block-id': node.attrs.blockId,
				style: `width:${node.attrs.width}%;margin:1em auto`
			},
			['figcaption', 0]
		],
		addNodeView() {
			return ({ node: initial, editor, getPos }) => {
				let node = initial;
				let disposed = false;
				let assetKey = '';
				let imageUrl = '';
				let request = 0;
				const dom = document.createElement('figure');
				dom.className = 'writing-figure my-5 mx-auto';
				const controls = document.createElement('div');
				controls.contentEditable = 'false';
				controls.className = 'mb-2 flex flex-wrap justify-center gap-1';
				const img = document.createElement('img');
				img.className = 'mx-auto max-w-full cursor-zoom-in rounded object-contain';
				img.draggable = false;
				img.onclick = () => {
					if (imageUrl) showImage(imageUrl, node.attrs.alt, t);
				};
				const status = document.createElement('p');
				status.className = 'text-center text-xs text-gray-500';
				status.contentEditable = 'false';
				const readingNotice = document.createElement('p');
				readingNotice.className = 'mt-2 text-xs text-amber-700 dark:text-amber-300';
				readingNotice.contentEditable = 'false';
				const contentDOM = document.createElement('figcaption');
				contentDOM.className = 'mt-2 min-h-5 text-center text-sm text-gray-600 dark:text-gray-300';
				contentDOM.setAttribute('aria-label', t('图注'));
				// 自动图号前缀放在图注内容之外，学生手写的「图 N」不会被改写，也不会出现「图 1 图 1」。
				const figurePrefix = document.createElement('span');
				figurePrefix.className = 'mr-1 font-medium';
				figurePrefix.setAttribute('contenteditable', 'false');
				figurePrefix.dataset.testid = 'writing-figure-number';
				/** 当前这张图在正文里的顺序号（从 1 开始）；取不到位置时不编号。 */
				const figureOrdinal = () => {
					const pos = getPos();
					if (typeof pos !== 'number') return 0;
					let before = 0;
					editor.state.doc.descendants((child, childPos) => {
						if (childPos >= pos) return false;
						if (child.type.name === 'writingImage') before += 1;
						return true;
					});
					return before + 1;
				};
				const details = document.createElement('details');
				details.contentEditable = 'false';
				details.className = 'mt-2 text-sm';
				const summary = document.createElement('summary');
				summary.className = 'cursor-pointer text-xs text-gray-500';
				summary.textContent = t('查看／校对识别文字');
				const input = document.createElement('textarea');
				input.className = 'mt-2 min-h-28 w-full rounded border bg-transparent p-2 text-sm';
				input.setAttribute('aria-label', t('图片识别文字'));
				input.maxLength = 200000;
				const hint = document.createElement('p');
				hint.className = 'my-1 text-xs text-gray-500';
				hint.textContent = t('识别文字仅供核对，不会自动加入正文。');
				const setAttrs = (attrs: Record<string, unknown>) => {
					const pos = getPos();
					if (typeof pos === 'number' && editor.isEditable)
						editor.view.dispatch(
							editor.state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, ...attrs })
						);
				};
				input.onchange = () =>
					setAttrs(
						node.attrs.nativeText && (!options.imageReading() || !node.attrs.transcription)
							? { nativeText: input.value, nativeTextEdited: true }
							: { transcription: input.value, transcriptionEdited: true }
					);
				function button(
					label: string,
					callback: () => void | Promise<void>,
					parent: HTMLElement = controls
				) {
					const el = document.createElement('button');
					el.type = 'button';
					el.className = buttonClass;
					el.textContent = t(label);
					el.onclick = async () => {
						el.disabled = true;
						try {
							await callback();
						} catch {
							status.textContent = t('操作失败，请重试。');
						} finally {
							el.disabled = false;
						}
					};
					parent.append(el);
					return el;
				}
				const width = document.createElement('select');
				width.className = buttonClass + ' bg-transparent';
				width.setAttribute('aria-label', t('图片宽度'));
				for (const value of [40, 70, 100]) {
					const option = new Option(`${value}%`, String(value));
					width.add(option);
				}
				width.onchange = () => setAttrs({ width: Number(width.value) });
				controls.append(width);
				function move(direction: -1 | 1) {
					const pos = getPos();
					if (typeof pos !== 'number') return;
					const resolved = editor.state.doc.resolve(pos);
					const index = resolved.index();
					const siblingIndex = index + direction;
					if (siblingIndex < 0 || siblingIndex >= resolved.parent.childCount) return;
					const sibling = resolved.parent.child(siblingIndex);
					const from = direction < 0 ? pos - sibling.nodeSize : pos;
					editor.view.dispatch(
						editor.state.tr.replaceWith(
							from,
							from + node.nodeSize + sibling.nodeSize,
							Fragment.fromArray(direction < 0 ? [node, sibling] : [sibling, node])
						)
					);
				}
				button('上移', () => move(-1));
				button('下移', () => move(1));
				button('删除图片', () => {
					const pos = getPos();
					if (typeof pos === 'number')
						editor.commands.deleteRange({ from: pos, to: pos + node.nodeSize });
				});
				const replaceInput = document.createElement('input');
				replaceInput.type = 'file';
				replaceInput.accept = 'image/png,image/jpeg,image/webp';
				replaceInput.hidden = true;
				replaceInput.onchange = async () => {
					const file = replaceInput.files?.[0];
					if (!file) return;
					status.textContent = t('上传中…');
					try {
						const result = await extractImportImages(
							localStorage.token,
							options.sessionId(),
							[file],
							'reference'
						);
						if (!disposed) {
							setAttrs({ ...result.content_json.content![0].attrs, width: node.attrs.width });
							status.textContent = '';
						}
					} catch {
						status.textContent = t('图片上传失败，请重试。');
					}
					replaceInput.value = '';
				};
				const replaceBtn = button('替换图片', () => replaceInput.click());
				if (options.hideRecognitionControls) {
					replaceBtn.hidden = true;
				}
				controls.append(replaceInput);
				const recognize = button(
					'读取参考图片',
					async () => {
						const ref = `${node.attrs.materialId}/${node.attrs.blockId}`;
						status.textContent = t('正在识别图片…');
						const result = await readWritingImage(
							localStorage.token,
							options.sessionId(),
							node.attrs.materialId,
							node.attrs.blockId
						);
						if (disposed || ref !== `${node.attrs.materialId}/${node.attrs.blockId}`) return;
						const block = result.blocks[0];
						setAttrs({
							materialId: result.material_id,
							transcription: block.text,
							transcriptionEdited: false,
							readStatus: block.status,
							readDetail: block.detail
						});
						status.textContent = block.text
							? ''
							: t(
									block.status === 'read'
										? '未发现可提取文字，原图已保留。'
										: '未能读出图片文字，可重试或手动补充正文。'
								);
						details.open = true;
					},
					details
				);
				const insert = button(
					'将这些文字插入正文',
					() => {
						const pos = getPos();
						if (typeof pos !== 'number' || !input.value.trim()) return;
						options.onTranscription?.({
							material_id: node.attrs.materialId,
							block_id: node.attrs.blockId
						});
						editor
							.chain()
							.focus()
							.insertContentAt(pos + node.nodeSize, textDocument(input.value).content!)
							.run();
					},
					details
				);
				details.prepend(summary, hint, input);
				dom.append(controls, img, status, figurePrefix, contentDOM, readingNotice, details);
				function render() {
					dom.style.width = `${node.attrs.width}%`;
					const ordinal = figureOrdinal();
					figurePrefix.textContent =
						ordinal > 0 && !captionHasFigurePrefix(node.textContent ?? '')
							? t('图 {{n}}', { n: ordinal })
							: '';
					figurePrefix.hidden = figurePrefix.textContent === '';
					controls.hidden = !editor.isEditable;
					readingNotice.textContent =
						options.imageReading() && node.attrs.readStatus === 'unreadable'
							? t(node.attrs.readDetail || '未能读出图片文字，可重试或手动补充正文。')
							: '';
					if (
						options.imageReading() &&
						node.attrs.readStatus !== 'unreadable' &&
						!status.textContent &&
						imageUrl
					) {
						status.textContent = t('已随稿直传给多模态 AI 阅读');
					}
					width.value = String(node.attrs.width);
					const native =
						node.attrs.nativeText && (!options.imageReading() || !node.attrs.transcription);
					summary.textContent = t(native ? '查看／编辑文字层' : '查看／校对识别文字');
					details.hidden =
						Boolean(options.hideRecognitionControls) ||
						(!options.imageReading() && !node.attrs.transcription && !node.attrs.nativeText);
					recognize.hidden =
						Boolean(options.hideRecognitionControls) ||
						!editor.isEditable ||
						!options.imageReading();
					insert.hidden =
						Boolean(options.hideRecognitionControls) ||
						!editor.isEditable ||
						(!options.imageReading() && !native);
					input.readOnly = !editor.isEditable || (!options.imageReading() && !native);
					if (document.activeElement !== input)
						input.value = native ? node.attrs.nativeText : node.attrs.transcription;
					img.alt = node.attrs.alt || t('稿件图片');
					const key = `${node.attrs.materialId}/${node.attrs.blockId}`;
					if (assetKey === key) return;
					assetKey = key;
					const current = ++request;
					status.textContent = t('正在加载图片…');
					const loadBlob = options.fetchAsset
						? options.fetchAsset(node.attrs.materialId, node.attrs.blockId + '.jpg')
						: getWritingMaterialAsset(
								localStorage.token,
								node.attrs.materialId,
								node.attrs.blockId + '.jpg',
								options.submissionId?.()
							);
					loadBlob
						.then((blob) => {
							if (disposed || current !== request) return;
							if (imageUrl) URL.revokeObjectURL(imageUrl);
							imageUrl = URL.createObjectURL(blob);
							img.src = imageUrl;
							status.textContent =
								options.imageReading() && node.attrs.readStatus !== 'unreadable'
									? t('已随稿直传给多模态 AI 阅读')
									: '';
						})
						.catch(() => {
							if (!disposed && current === request)
								status.textContent = t('图片加载失败，请重新打开稿件。');
						});
				}
				render();
				editor.on('update', render);
				return {
					dom,
					contentDOM,
					update(next) {
						if (next.type !== node.type) return false;
						node = next;
						render();
						return true;
					},
					stopEvent(event) {
						return (
							!contentDOM.contains(event.target as globalThis.Node) && event.target !== contentDOM
						);
					},
					ignoreMutation(mutation) {
						return mutation.type !== 'selection' && !contentDOM.contains(mutation.target);
					},
					destroy() {
						disposed = true;
						editor.off('update', render);
						if (imageUrl) URL.revokeObjectURL(imageUrl);
					}
				};
			};
		}
	});
	const note = Node.create({
		name: 'writingNote',
		group: 'inline',
		inline: true,
		atom: true,
		addAttributes: () =>
			storedAttributes({ materialId: '', blockId: '', label: '', note: '', kind: 'footnote' }),
		parseHTML: () => [{ tag: 'sup[data-writing-note]' }],
		renderHTML: ({ node }) => [
			'sup',
			{
				'data-writing-note': '',
				'data-writing-attrs': JSON.stringify(node.attrs),
				title: node.attrs.note
			},
			`[${node.attrs.label}]`
		],
		addNodeView:
			() =>
			({ node: initial, editor, getPos }) => {
				let node = initial;
				const dom = document.createElement('sup');
				dom.className = 'cursor-pointer text-sky-700';
				dom.contentEditable = 'false';
				const render = () => {
					dom.textContent = `[${node.attrs.label}]`;
					dom.title = node.attrs.note;
				};
				dom.onclick = () => {
					const dialog = document.createElement('dialog');
					dialog.className = 'w-[min(90vw,32rem)] rounded-xl bg-white p-5 dark:bg-gray-900';
					const label = document.createElement('label');
					label.textContent = t('脚注／注释');
					const input = document.createElement('textarea');
					input.className = 'mt-3 min-h-32 w-full rounded border bg-transparent p-2';
					input.value = node.attrs.note;
					input.readOnly = !editor.isEditable;
					label.append(input);
					const save = document.createElement('button');
					save.className = buttonClass;
					save.textContent = t(editor.isEditable ? 'Save' : 'Close');
					save.onclick = () => {
						const pos = getPos();
						if (editor.isEditable && typeof pos === 'number')
							editor.view.dispatch(
								editor.state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, note: input.value })
							);
						dialog.close();
					};
					dialog.append(label, save);
					dialog.onclose = () => dialog.remove();
					document.body.append(dialog);
					dialog.showModal();
				};
				render();
				return {
					dom,
					update(next) {
						if (next.type !== node.type) return false;
						node = next;
						render();
						return true;
					}
				};
			}
	});
	const placeholder = Node.create({
		name: 'writingPlaceholder',
		group: 'block',
		atom: true,
		addAttributes: () => storedAttributes({ materialId: '', blockId: '', label: '' }),
		parseHTML: () => [{ tag: 'aside[data-writing-placeholder]' }],
		renderHTML: ({ node }) => [
			'aside',
			{
				'data-writing-placeholder': '',
				'data-writing-attrs': JSON.stringify(node.attrs),
				class: 'my-3 border-l-2 border-amber-400 pl-3 text-sm'
			},
			t(node.attrs.label)
		]
	});
	const mathNode = (name: 'mathInline' | 'mathBlock') =>
		Node.create({
			name,
			group: name === 'mathInline' ? 'inline' : 'block',
			inline: name === 'mathInline',
			atom: true,
			selectable: true,
			addAttributes: () => ({
				latex: {
					default: '',
					parseHTML: (element: HTMLElement) => element.getAttribute('data-latex') ?? '',
					renderHTML: (attributes: Record<string, unknown>) => ({
						'data-latex': attributes.latex
					})
				}
			}),
			parseHTML: () => [
				{ tag: name === 'mathInline' ? 'span[data-math-inline]' : 'div[data-math-block]' }
			],
			renderHTML: ({ node }) => [
				name === 'mathInline' ? 'span' : 'div',
				{
					[name === 'mathInline' ? 'data-math-inline' : 'data-math-block']: '',
					'data-latex': node.attrs.latex
				},
				node.attrs.latex
			],
			// 文本投影必须与后端 document_text 逐字一致：行内 `$latex$`、块级 `$$latex$$`。
			// 少了这一条，editor.getText() 会静默丢掉公式，来源映射与字数差分随之错位。
			renderText: ({ node }) =>
				name === 'mathInline' ? `$${node.attrs.latex}$` : `$$${node.attrs.latex}$$`,
			addNodeView() {
				return ({ node: initial, editor, getPos }) => {
					let node = initial;
					// 弹窗挂在 document.body 上，节点视图销毁时必须自己收掉，否则编辑器卸载后会留下孤立模态框。
					let dialog: HTMLDialogElement | null = null;
					const dom = document.createElement(name === 'mathInline' ? 'span' : 'div');
					dom.className =
						name === 'mathInline'
							? 'writing-math writing-math-inline cursor-pointer'
							: 'writing-math writing-math-block my-3 cursor-pointer text-center';
					dom.contentEditable = 'false';
					const render = () => {
						dom.dataset.latex = node.attrs.latex;
						dom.innerHTML = renderFormulaHtml(node.attrs.latex, name === 'mathBlock');
						dom.setAttribute('role', 'img');
						dom.setAttribute('aria-label', `${t('公式')}：${node.attrs.latex}`);
					};
					dom.onclick = () => {
						if (!editor.isEditable) return;
						const opened = document.createElement('dialog');
						dialog = opened;
						opened.className = 'w-[min(90vw,32rem)] rounded-xl bg-white p-5 dark:bg-gray-900';
						const label = document.createElement('label');
						label.textContent = t('编辑公式（LaTeX）');
						const input = document.createElement('textarea');
						input.className =
							'mt-3 min-h-24 w-full rounded border bg-transparent p-2 font-mono text-sm';
						input.value = node.attrs.latex;
						input.maxLength = 4096;
						const problem = document.createElement('p');
						problem.className = 'mt-2 text-xs text-amber-700 dark:text-amber-300';
						const save = document.createElement('button');
						save.className = buttonClass;
						save.textContent = t('Save');
						save.onclick = () => {
							const latex = input.value.trim();
							if (!latex) {
								problem.textContent = t('公式不能为空。');
								return;
							}
							// 节点可能已经被删除（撤销、删除公式）：getPos() 会抛 RangeError，这里只关弹窗。
							let pos: number | undefined;
							try {
								pos = getPos();
							} catch {
								pos = undefined;
							}
							if (typeof pos === 'number')
								editor.view.dispatch(
									editor.state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, latex })
								);
							opened.close();
						};
						const close = document.createElement('button');
						close.className = buttonClass;
						close.textContent = t('Close');
						close.onclick = () => opened.close();
						label.append(input);
						opened.append(label, problem, save, close);
						opened.onclose = () => {
							opened.remove();
							if (dialog === opened) dialog = null;
						};
						document.body.append(opened);
						opened.showModal();
					};
					render();
					return {
						dom,
						update(next) {
							if (next.type !== node.type) return false;
							node = next;
							render();
							return true;
						},
						// KaTeX 生成的 DOM 不属于文档内容，任何变化都不回读进 ProseMirror。
						ignoreMutation: () => true,
						destroy() {
							dialog?.remove();
							dialog = null;
						}
					};
				};
			}
		});
	const anchorHighlight = Extension.create({
		name: 'writingAnchorHighlight',
		onDestroy() {
			clearAnchorHighlightTimer(this.editor);
		},
		addProseMirrorPlugins: () => [
			new Plugin<DecorationSet>({
				key: writingAnchorHighlightKey,
				state: {
					init: () => DecorationSet.empty,
					apply(transaction, value) {
						const meta = transaction.getMeta(writingAnchorHighlightKey);
						if (meta === null) return DecorationSet.empty;
						if (meta) return meta as DecorationSet;
						return value.map(transaction.mapping, transaction.doc);
					}
				},
				props: {
					decorations: (state) => writingAnchorHighlightKey.getState(state) ?? DecorationSet.empty
				}
			})
		]
	});
	const alignment = Extension.create({
		name: 'writingAlignment',
		addGlobalAttributes: () => [
			{
				types: ['paragraph', 'heading'],
				attributes: {
					textAlign: {
						default: null,
						parseHTML: writingAlignment,
						renderHTML: (attrs) =>
							attrs.textAlign ? { style: `text-align:${attrs.textAlign}` } : {}
					}
				}
			}
		]
	});
	const clipboard = Extension.create({
		name: 'writingClipboard',
		addProseMirrorPlugins: () => [
			new Plugin({
				key: writingClipboardKey,
				props: {
					transformCopied: (slice, view) => {
						if (!(view.state.selection instanceof AllSelection)) return slice;
						// Ctrl+A includes the document's outer paragraph boundaries. Copy
						// them as text-selection edges so pasting doesn't invent a new line.
						// Inner paragraphs and non-paragraph blocks keep their structure.
						return new Slice(
							slice.content,
							slice.content.firstChild?.type.name === 'paragraph' ? 1 : slice.openStart,
							slice.content.lastChild?.type.name === 'paragraph' ? 1 : slice.openEnd
						);
					}
				}
			})
		]
	});
	// 纯文本粘贴（Typora 源码模式、纯 .md 文本）里带明确的 Markdown 块级结构时转成富文本；
	// 普通中文段落原样粘贴，只有块级结构才触发，单独的行内写法不触发。
	const markdownPaste = Extension.create({
		name: 'writingMarkdownPaste',
		addProseMirrorPlugins() {
			const { schema } = this.editor;
			const parse = (text: string, $context: ResolvedPos, plain: boolean): Slice | null => {
				// 学生明确要纯文本（Shift+粘贴）时按纯文本处理；光标在代码块里也不转换。
				if (plain || $context.parent.type.spec.code) return null;
				const html = writingMarkdownHtml(text);
				if (!html) return null;
				const body = new globalThis.DOMParser().parseFromString(html, 'text/html').body;
				convertMarkdownFormulas(body);
				options.onMarkdownPaste?.();
				return ProseMirrorDOMParser.fromSchema(schema).parseSlice(body, {
					preserveWhitespace: false
				});
			};
			return [
				new Plugin({
					key: writingMarkdownPasteKey,
					props: { clipboardTextParser: parse as EditorProps['clipboardTextParser'] }
				})
			];
		}
	});
	return [
		image,
		note,
		placeholder,
		mathNode('mathInline'),
		mathNode('mathBlock'),
		anchorHighlight,
		alignment,
		clipboard,
		markdownPaste,
		...(['superscript', 'subscript'] as const).map((name) =>
			Mark.create({
				name,
				parseHTML: () => [{ tag: name === 'superscript' ? 'sup' : 'sub' }],
				renderHTML: ({ HTMLAttributes }) => [
					name === 'superscript' ? 'sup' : 'sub',
					mergeAttributes(HTMLAttributes),
					0
				]
			})
		)
	];
}
