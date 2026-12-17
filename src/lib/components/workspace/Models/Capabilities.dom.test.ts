// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import { afterEach, expect, test, vi } from 'vitest';
import Capabilities from './Capabilities.svelte';

afterEach(cleanup);
const context = new Map([['i18n', readable({ t: (key: string) => key })]]);

test('renders native PDF probe button and status indicators', async () => {
	const onProbe = vi.fn();
	const rendered = render(Capabilities, {
		props: {
			capabilities: { vision: true, pdf_input: false },
			canProbePdfInput: true,
			pdfProbeBusy: false,
			pdfProbeResult: null,
			onProbePdfInput: onProbe
		},
		context
	});

	const button = screen.getByRole('button', { name: '测试原生 PDF 接收' }) as HTMLButtonElement;
	expect(button.disabled).toBe(false);
	await fireEvent.click(button);
	expect(onProbe).toHaveBeenCalledTimes(1);

	await rendered.rerender({
		capabilities: { vision: true, pdf_input: true },
		canProbePdfInput: true,
		pdfProbeBusy: false,
		pdfProbeResult: { status: 'supported', supported: true },
		onProbePdfInput: onProbe
	});
	expect(screen.getByText('支持原生 PDF 接收')).toBeTruthy();

	await rendered.rerender({
		capabilities: { vision: true, pdf_input: false },
		canProbePdfInput: true,
		pdfProbeBusy: true,
		pdfProbeResult: { status: 'ignored', supported: false, detail: '网关忽略了文件' },
		onProbePdfInput: onProbe
	});
	const busyBtn = screen.getByRole('button', { name: '测试中…' }) as HTMLButtonElement;
	expect(busyBtn.disabled).toBe(true);
	expect(screen.getByText(/不支持原生 PDF（将自动使用图文直读）/)).toBeTruthy();
	expect(screen.getByText(/网关忽略了文件/)).toBeTruthy();
});
