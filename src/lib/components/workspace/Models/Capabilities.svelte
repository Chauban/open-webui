<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import Checkbox from '$lib/components/common/Checkbox.svelte';
	import Tooltip from '$lib/components/common/Tooltip.svelte';
	import { marked } from 'marked';

	const i18n: Writable<i18nType> = getContext('i18n');

	const capabilityLabels = {
		vision: {
			label: $i18n.t('Vision'),
			description: $i18n.t('Model accepts image inputs')
		},
		pdf_input: {
			label: $i18n.t('Native PDF Input'),
			description: $i18n.t(
				'Model and endpoint natively accept PDF file inputs (type: file / input_file). Check only when the provider supports it.'
			)
		},
		file_upload: {
			label: $i18n.t('File Upload'),
			description: $i18n.t('Model accepts file inputs')
		},
		file_context: {
			label: $i18n.t('File Context'),
			description: $i18n.t('Inject file content into conversation context')
		},
		web_search: {
			label: $i18n.t('Web Search'),
			description: $i18n.t('Model can search the web for information')
		},
		image_generation: {
			label: $i18n.t('Image Generation'),
			description: $i18n.t('Model can generate images based on text prompts')
		},
		code_interpreter: {
			label: $i18n.t('Code Interpreter'),
			description: $i18n.t('Model can execute code and perform calculations')
		},
		terminal: {
			label: $i18n.t('Terminal'),
			description: $i18n.t(
				'Model can access Open Terminal for command execution and file management'
			)
		},
		usage: {
			label: $i18n.t('Usage'),
			description: $i18n.t(
				'Sends `stream_options: { include_usage: true }` in the request.\nSupported providers will return token usage information in the response when set.'
			)
		},
		citations: {
			label: $i18n.t('Citations'),
			description: $i18n.t('Displays citations in the response')
		},
		status_updates: {
			label: $i18n.t('Status Updates'),
			description: $i18n.t('Displays status updates (e.g., web search progress) in the response')
		},
		memory: {
			label: $i18n.t('Memory'),
			description: $i18n.t('Inject stored memories into conversation context')
		},
		reasoning: {
			label: $i18n.t('Thinking control'),
			description: $i18n.t(
				'Model accepts the thinking setting (off / low / medium / high). Check only when the provider supports it; the connection decides the request format.'
			)
		},
		builtin_tools: {
			label: $i18n.t('Builtin Tools'),
			description: $i18n.t(
				'Automatically inject system tools in native function calling mode (e.g., timestamps, memory, chat history, notes, etc.)'
			)
		}
	};

	type Capability = keyof typeof capabilityLabels;
	type PdfProbeResult = {
		status: string;
		supported: boolean;
		detail?: string;
		checked_at?: number;
	};

	export let capabilities: Partial<Record<Capability, boolean>> = {};
	export let canProbePdfInput = false;
	export let pdfProbeBusy = false;
	export let pdfProbeResult: PdfProbeResult | null = null;
	export let onProbePdfInput: (() => void | Promise<void>) | null = null;

	const setCapability = (capability: Capability, checked: boolean) => {
		capabilities[capability] = checked;
		capabilities = capabilities;
	};

	// Hide file_context when file_upload is disabled
	$: visibleCapabilities = (Object.keys(capabilityLabels) as Capability[]).filter((cap) => {
		if (cap === 'file_context' && !capabilities.file_upload) {
			return false;
		}
		return true;
	});
</script>

<div>
	<div class="mb-1.5 text-xs text-gray-400 dark:text-gray-600">{$i18n.t('Capabilities')}</div>
	<div class="grid grid-cols-1 gap-x-5 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
		{#each visibleCapabilities as capability}
			<div class="flex min-h-6 items-center gap-2.5">
				<Checkbox
					ariaLabel={$i18n.t(capabilityLabels[capability].label)}
					state={capabilities[capability] ? 'checked' : 'unchecked'}
					on:change={(e) => {
						setCapability(capability, e.detail === 'checked');
					}}
				/>
				<button
					type="button"
					class="min-w-0 cursor-pointer text-left text-xs text-gray-600 dark:text-gray-400"
					on:click={() => setCapability(capability, !capabilities[capability])}
				>
					<Tooltip
						as="span"
						className="block min-w-0"
						content={marked.parse(capabilityLabels[capability].description)}
					>
						<span class="block truncate">{$i18n.t(capabilityLabels[capability].label)}</span>
					</Tooltip>
				</button>
			</div>
		{/each}
	</div>

	{#if canProbePdfInput && onProbePdfInput}
		<div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
			<Tooltip
				content={$i18n.t(
					'发送一份 1 页极简 PDF 探针测试接口与模型是否原生支持 PDF 直读，并自动更新上方「Native PDF Input」勾选状态。'
				)}
			>
				<button
					type="button"
					disabled={pdfProbeBusy}
					class="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-2.5 py-1 text-xs font-medium text-gray-700 transition hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-200 dark:hover:bg-gray-800"
					on:click={() => onProbePdfInput?.()}
				>
					{pdfProbeBusy ? $i18n.t('测试中…') : $i18n.t('测试原生 PDF 接收')}
				</button>
			</Tooltip>
			{#if pdfProbeResult}
				{#if pdfProbeResult.supported}
					<span class="text-emerald-700 dark:text-emerald-400">
						{$i18n.t('支持原生 PDF 接收')}
					</span>
				{:else}
					<span class="text-amber-700 dark:text-amber-400">
						{$i18n.t('不支持原生 PDF（将自动使用图文直读）')}{pdfProbeResult.detail
							? ` · ${pdfProbeResult.detail}`
							: ''}
					</span>
				{/if}
			{/if}
		</div>
	{/if}
</div>
