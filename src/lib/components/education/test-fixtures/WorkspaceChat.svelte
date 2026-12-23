<script lang="ts">
	import { onMount } from 'svelte';
	export let chatIdProp = '';
	const initialChatId = chatIdProp;
	export let revisionMode = false;
	export let readingBusy = false;
	// 与真实 Chat 一样双向绑定：聊天侧一轮回复流式期间为 true，结束后回到 false。
	export let revisionResponseBusy = false;
	export let conversationLoading = false;
	export let showRightPanel = true;
	export let onSelectedModelsChange;
	export let beforeSend: () => Promise<void>;
	let prompt = '';
	let sent = false;
	onMount(() => {
		conversationLoading = false;
		onSelectedModelsChange(['teaching-model']);
	});
</script>

<div
	data-testid="workspace-chat"
	data-chat-id={chatIdProp}
	data-initial-chat-id={initialChatId}
	aria-busy={revisionMode && readingBusy}
>
	<slot name="input-accessory" />
	<input aria-label="Test message" bind:value={prompt} />
	<button
		on:click={async () => {
			try {
				await beforeSend();
				prompt = '';
				sent = true;
			} catch {
				/* retain input */
			}
		}}>Test send</button
	>
	<button on:click={() => (revisionResponseBusy = !revisionResponseBusy)}>Test stream</button>
	{#if sent}<span>Test sent</span>{/if}
	{#if showRightPanel}<slot name="right-panel" />{/if}
</div>
