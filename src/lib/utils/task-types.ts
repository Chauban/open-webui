import type { TaskMode } from '$lib/apis/education';

export const TASK_TYPES = [
	{
		key: 'from_scratch',
		title: '从零写作',
		hint: '从空白开始，在写作与讨论中完成作业。',
		requiresBaseline: false,
		readerCheck: true
	},
	{
		key: 'revise_argument',
		title: '初稿修订',
		hint: '先确认初稿，完成 AI 初读后再讨论和修改。',
		requiresBaseline: true,
		readerCheck: false
	}
] as const;

export const isRevision = (mode?: string | null) =>
	TASK_TYPES.some((type) => type.key === mode && type.requiresBaseline);
export const taskTypeLabel = (mode: TaskMode) =>
	TASK_TYPES.find((type) => type.key === mode)!.title;
