// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test } from 'vitest';
import AssignmentImageReadingSettings from './AssignmentImageReadingSettings.svelte';

afterEach(cleanup);
const context = new Map([
	[
		'i18n',
		readable({
			t: (key: string, values: Record<string, string> = {}) =>
				Object.entries(values).reduce(
					(text, [name, value]) => text.replace(`{{${name}}}`, value),
					key
				)
		})
	]
]);

test('图片直读默认开启，老师可开关，备用识图模型展示清晰', async () => {
	render(AssignmentImageReadingSettings, { props: { platformModel: null }, context });
	const toggle = screen.getByRole('switch', {
		name: 'AI 读取参考图片'
	}) as HTMLInputElement;
	expect(toggle.checked).toBe(true);
	expect(screen.getByText('备用识图模型（仅非视觉模型时使用）：Not configured')).toBeTruthy();
	await fireEvent.click(toggle);
	expect(toggle.checked).toBe(false);
	await fireEvent.click(toggle);
	expect(toggle.checked).toBe(true);
});

test('回显已开启的作业，并提示识别结果需核对', () => {
	render(AssignmentImageReadingSettings, {
		props: {
			enabled: true,
			platformModel: { id: 'platform-vision', name: '平台识图 A', available: true }
		},
		context
	});
	expect(
		(screen.getByRole('switch', { name: 'AI 读取参考图片' }) as HTMLInputElement).checked
	).toBe(true);
	expect(screen.getByText(/识别结果请对照原图核对/)).toBeTruthy();
	expect(screen.queryByRole('status')).toBeNull();
	expect(screen.getByText('备用识图模型（仅非视觉模型时使用）：平台识图 A')).toBeTruthy();
	expect(screen.queryByRole('combobox')).toBeNull();
});

test('展示平台已配置但不可用的备用识图模型，不显示作业辅导模型作为替代', () => {
	render(AssignmentImageReadingSettings, {
		props: { enabled: true, platformModel: { id: 'gone', name: '原识图模型', available: false } },
		context
	});
	expect(screen.getByText('备用识图模型（仅非视觉模型时使用）：原识图模型')).toBeTruthy();
	expect(screen.queryByRole('combobox')).toBeNull();
});

test('两项开关相互独立，关闭参考图阅读不影响开启照片转正文', async () => {
	render(AssignmentImageReadingSettings, {
		props: {
			enabled: false,
			photoTranscriptionModel: { id: 'photo', name: '手写转录模型', available: true },
			platformModel: null
		},
		context
	});
	const photo = screen.getByRole('switch', { name: '照片转正文' }) as HTMLInputElement;
	const reference = screen.getByRole('switch', { name: 'AI 读取参考图片' }) as HTMLInputElement;
	await fireEvent.click(photo);
	expect(photo.checked).toBe(true);
	expect(reference.checked).toBe(false);
	expect(screen.queryByRole('status')).toBeNull();
});
