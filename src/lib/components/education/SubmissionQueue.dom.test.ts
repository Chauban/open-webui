// @vitest-environment jsdom
import { render, waitFor } from '@testing-library/svelte';
import { writable, readable } from 'svelte/store';
import { expect, test, vi } from 'vitest';
import SubmissionQueue from './SubmissionQueue.svelte';
import { getTeacherReview, markEducationNotificationsRead } from '$lib/apis/education';
import { educationNotificationSummary } from '$lib/stores';

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));
vi.mock('$lib/stores', () => ({
	config: writable(null),
	educationNotificationSummary: writable(null)
}));
vi.mock('$lib/apis/education', () => ({
	getTeacherReview: vi.fn(),
	getTeacherAssignments: vi.fn(),
	getTeacherClassrooms: vi.fn(),
	markEducationNotificationsRead: vi.fn(),
	getEducationNotificationSummary: vi.fn().mockResolvedValue({
		total: 1,
		by_type: { submission_created: 1 },
		by_assignment: { B: { submission_created: 1 } }
	})
}));

test('scoped queue ignores badge writes and other assignments, and stops when unmounted mid-request', async () => {
	vi.mocked(getTeacherReview).mockResolvedValue({ items: [], total: 0 });
	const page = render(SubmissionQueue, {
		props: { assignmentId: 'A' },
		context: new Map([['i18n', readable({ t: (key: string) => key })]])
	});
	await waitFor(() => expect(markEducationNotificationsRead).toHaveBeenCalledTimes(1));
	const notify = (id: string) =>
		window.dispatchEvent(new CustomEvent('education:submission-created', { detail: id }));
	educationNotificationSummary.update((summary) => summary);
	notify('B');
	expect(getTeacherReview).toHaveBeenCalledTimes(1);
	let finish!: () => void;
	vi.mocked(getTeacherReview).mockImplementationOnce(
		() =>
			new Promise((resolve) => {
				finish = () => resolve({ items: [], total: 0 });
			})
	);
	notify('A');
	notify('A');
	expect(getTeacherReview).toHaveBeenCalledTimes(2);
	page.unmount();
	finish();
	notify('A');
	await new Promise((resolve) => setTimeout(resolve, 0));
	expect(getTeacherReview).toHaveBeenCalledTimes(2);
	expect(markEducationNotificationsRead).toHaveBeenCalledTimes(1);
});
