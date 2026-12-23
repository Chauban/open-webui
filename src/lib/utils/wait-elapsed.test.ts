import { expect, test } from 'vitest';
import { waitElapsedParts, waitElapsedSeconds } from './wait-elapsed';

test('已等待时间拆成分钟和秒', () => {
	expect(waitElapsedParts(0)).toEqual({ minutes: 0, seconds: 0 });
	expect(waitElapsedParts(999)).toEqual({ minutes: 0, seconds: 0 });
	expect(waitElapsedParts(1000)).toEqual({ minutes: 0, seconds: 1 });
	expect(waitElapsedParts(61_000)).toEqual({ minutes: 1, seconds: 1 });
	expect(waitElapsedParts(3_601_000)).toEqual({ minutes: 60, seconds: 1 });
});

test('负数按 0 处理，不出现负秒', () => {
	expect(waitElapsedParts(-5000)).toEqual({ minutes: 0, seconds: 0 });
	expect(waitElapsedSeconds(-5000)).toBe(0);
	expect(waitElapsedSeconds(90_000)).toBe(90);
});
