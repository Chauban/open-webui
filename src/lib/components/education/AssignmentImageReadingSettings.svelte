<script lang="ts">
	import { getContext } from 'svelte';
	import type { Writable } from 'svelte/store';
	import type { i18n as I18n } from 'i18next';
	import type { ImageParsingModelView } from '$lib/apis/education';
	import { RW_SUBCARD } from './authoring-styles';

	export let enabled = false;
	export let photoEnabled = false;
	export let platformModel: ImageParsingModelView | null = null;
	export let photoTranscriptionModel: ImageParsingModelView | null = null;
	const i18n = getContext<Writable<I18n>>('i18n');
</script>

<div class="space-y-2.5">
	<div class="grid gap-3 md:grid-cols-2">
		<div class="{RW_SUBCARD} flex flex-col justify-between gap-2 p-3.5">
			<div class="space-y-1.5">
				<label
					class="flex cursor-pointer items-center justify-between gap-3 text-sm font-medium text-[#253448] dark:text-gray-100"
				>
					<span>{$i18n.t('照片转正文')}</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center">
						<input type="checkbox" role="switch" bind:checked={photoEnabled} class="peer sr-only" />
						<span
							class="absolute inset-0 rounded-full bg-gray-300 transition-colors peer-checked:bg-[#20406A] dark:bg-gray-600 dark:peer-checked:bg-sky-400"
						></span>
						<span
							class="absolute left-0.5 size-4 rounded-full bg-white transition-transform peer-checked:translate-x-4 dark:bg-gray-900"
						></span>
					</span>
				</label>
				<p class="text-xs leading-relaxed text-[#647084] dark:text-gray-400">
					{$i18n.t(
						'允许学生把手写或打印稿照片转为可编辑正文，原图保留供核对。只转录、不润色，默认关闭。'
					)}
				</p>
			</div>
			<div class="space-y-1 border-t border-[#ECEFF3] pt-2 dark:border-gray-800">
				<p class="break-words text-[11px] text-[#647084] dark:text-gray-300">
					{$i18n.t('照片转正文模型：{{model}}', {
						model: photoTranscriptionModel?.name ?? $i18n.t('Not configured')
					})}
				</p>
				{#if photoEnabled && !photoTranscriptionModel?.available}
					<p role="status" class="text-[11px] text-amber-700 dark:text-amber-300">
						{$i18n.t('照片转正文模型尚未配置或不可用，请联系管理员。')}
					</p>
				{/if}
			</div>
		</div>

		<div class="{RW_SUBCARD} flex flex-col justify-between gap-2 p-3.5">
			<div class="space-y-1.5">
				<label
					class="flex cursor-pointer items-center justify-between gap-3 text-sm font-medium text-[#253448] dark:text-gray-100"
				>
					<span>{$i18n.t('AI 读取参考图片')}</span>
					<span class="relative inline-flex h-5 w-9 shrink-0 items-center">
						<input type="checkbox" role="switch" bind:checked={enabled} class="peer sr-only" />
						<span
							class="absolute inset-0 rounded-full bg-gray-300 transition-colors peer-checked:bg-[#20406A] dark:bg-gray-600 dark:peer-checked:bg-sky-400"
						></span>
						<span
							class="absolute left-0.5 size-4 rounded-full bg-white transition-transform peer-checked:translate-x-4 dark:bg-gray-900"
						></span>
					</span>
				</label>
				<p class="text-xs leading-relaxed text-[#647084] dark:text-gray-400">
					{$i18n.t(
						'允许学生按需读取参考图片中的文字和图表信息，供 AI 辅导参考；不会自动加入正文。默认关闭，原图始终可上传、查看和提交。'
					)}
				</p>
			</div>
			<div class="space-y-1 border-t border-[#ECEFF3] pt-2 dark:border-gray-800">
				<p class="break-words text-[11px] text-[#647084] dark:text-gray-300">
					{$i18n.t('参考图片识读模型：{{model}}', {
						model: platformModel?.name ?? $i18n.t('Not configured')
					})}
				</p>
				{#if enabled && !platformModel?.available}
					<p role="status" class="text-[11px] text-amber-700 dark:text-amber-300">
						{$i18n.t('参考图片识读模型尚未配置或不可用，请联系管理员。')}
					</p>
				{/if}
			</div>
		</div>
	</div>

	<p class="text-xs leading-relaxed text-[#647084] dark:text-gray-400">
		{$i18n.t('两项能力独立设置。关闭不会删除已有正文、原图或历史提交；识别结果请对照原图核对。')}
	</p>
</div>
