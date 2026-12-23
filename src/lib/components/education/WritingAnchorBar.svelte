<script lang="ts">
	import { getContext, onDestroy } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18nType } from 'i18next';
	import { getChatById } from '$lib/apis/chats';
	import type { RevisionReading } from '$lib/apis/education';
	import {
		anchorQuoteInText,
		contextAround,
		extractQuotedSegments,
		uniqueQuotes
	} from '$lib/utils/writing-anchor';
	import { highlightQuote } from './writing-document-extensions';

	const i18n = getContext<Writable<I18nType>>('i18n');

	export let editor: any = null;
	export let readings: RevisionReading[] = [];
	export let chatId = '';
	export let readonly = false;
	export let onAddToLedger: (quote: string, source: string) => void = () => {};

	type AnchorQuote = { text: string; source: string };

	const MAX_QUOTES = 20;

	let replyTexts: string[] = [];
	let requestToken = 0;
	let disposed = false;
	let expanded = false;
	let notice = '';
	let detail = '';

	const readingQuotes = (records: RevisionReading[]): AnchorQuote[] =>
		records.flatMap((record) => {
			const feedback = record.feedback;
			if (!feedback) return [];
			const structured = [
				feedback.strength?.quote ?? '',
				...(feedback.focus ?? []).map((item) => item.quote ?? '')
			];
			const prose = [
				feedback.understanding,
				feedback.strength?.feedback,
				...(feedback.focus ?? []).map((item) => item.feedback),
				feedback.overview
			];
			return [
				...structured.map((text) => ({ text: (text ?? '').trim(), source: record.purpose })),
				...prose.flatMap((text) =>
					extractQuotedSegments(text ?? '').map((quote) => ({
						text: quote,
						source: record.purpose
					}))
				)
			];
		});

	$: quotes = [
		...readingQuotes(readings ?? []),
		...replyTexts.flatMap((text) =>
			extractQuotedSegments(text).map((quote) => ({ text: quote, source: 'chat' }))
		)
	]
		.filter((quote) => uniqueQuotes([quote.text]).length > 0)
		.filter((quote, index, all) => all.findIndex((item) => item.text === quote.text) === index)
		.slice(0, MAX_QUOTES) as AnchorQuote[];

	// 对话回复只读一次：初读结构化引文已经在 readings 里，聊天只需要补上模型自由引用的原句。
	const loadReplies = async (id: string) => {
		const token = ++requestToken;
		if (!id) {
			replyTexts = [];
			return;
		}
		try {
			const chat = await getChatById(localStorage.token, id);
			if (disposed || token !== requestToken) return;
			const raw = chat?.chat ?? {};
			const stored = raw?.history?.messages ?? raw?.messages ?? {};
			const list = Array.isArray(stored) ? stored : Object.values(stored);
			replyTexts = list
				.filter((message: any) => message?.role === 'assistant')
				.map((message: any) =>
					typeof message?.content === 'string'
						? message.content
						: Array.isArray(message?.content)
							? message.content.map((part: any) => part?.text ?? '').join('\n')
							: ''
				)
				.filter((text: string) => text.length > 0);
		} catch {
			if (!disposed && token === requestToken) replyTexts = [];
		}
	};

	// 只读（已批改）工作区不再读取对话：定位条只保留初读引文，避免多余请求。
	$: if (chatId && !readonly) void loadReplies(chatId);
	// 只读或没有对话时同步作废在途请求：迟到的 getChatById 响应不得回写 replyTexts。
	$: if (!chatId || readonly) {
		requestToken++;
		replyTexts = [];
	}

	const locate = (quote: AnchorQuote) => {
		notice = '';
		detail = '';
		if (!editor?.state?.doc) return;
		// 4 秒自动清除由 writing-document-extensions 按 editor 统一计时，锚点条与台账共用。
		if (highlightQuote(editor, quote.text)) return;
		const snapshot = (readings ?? [])
			.map((record) => record.source_text ?? '')
			.find((text) => anchorQuoteInText(text, quote.text));
		notice = $i18n.t('该原句可能已被你修改。');
		detail = snapshot ? contextAround(snapshot, quote.text) : '';
	};

	onDestroy(() => {
		disposed = true;
		requestToken++;
	});
</script>

{#if quotes.length}
	<section class="mb-4 rounded-lg border border-gray-200 p-3 text-sm dark:border-gray-700">
		<div class="flex items-center justify-between gap-2">
			<span class="font-medium text-gray-700 dark:text-gray-200">
				{$i18n.t('AI 提到的原句')}
				<span class="ml-1 text-xs text-gray-500">{quotes.length}</span>
			</span>
			<button
				type="button"
				class="text-xs text-gray-500 underline"
				aria-expanded={expanded}
				on:click={() => (expanded = !expanded)}>{$i18n.t(expanded ? '收起' : '展开')}</button
			>
		</div>
		{#if expanded}
			<ul class="mt-2 space-y-2">
				{#each quotes as quote (quote.text)}
					<li class="rounded border border-gray-100 p-2 dark:border-gray-800">
						<p class="text-gray-700 dark:text-gray-200">{quote.text}</p>
						<div class="mt-1 flex flex-wrap gap-2 text-xs">
							<button
								type="button"
								class="text-sky-700 underline dark:text-sky-300"
								on:click={() => locate(quote)}>{$i18n.t('定位原文')}</button
							>
							{#if !readonly}
								<button
									type="button"
									class="text-gray-600 underline dark:text-gray-300"
									on:click={() => onAddToLedger(quote.text, quote.source)}
									>{$i18n.t('记入本轮台账')}</button
								>
							{/if}
						</div>
					</li>
				{/each}
			</ul>
		{/if}
		{#if notice}
			<p role="status" class="mt-2 text-xs text-amber-700 dark:text-amber-300">{notice}</p>
		{/if}
		{#if detail}
			<p class="mt-1 text-xs text-gray-500">{$i18n.t('阅读时的稿件里是：')}{detail}</p>
		{/if}
	</section>
{/if}
