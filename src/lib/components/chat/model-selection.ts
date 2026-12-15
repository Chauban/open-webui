export function resolveChatModelIds(
	selected: string[],
	available: { id: string }[],
	fixed: { id: string } | null
): string[] {
	if (fixed) return [fixed.id];
	return selected.map((id) => (available.some((model) => model.id === id) ? id : ''));
}
