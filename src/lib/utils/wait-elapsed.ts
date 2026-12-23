/** 已等待时间拆成分钟和秒，界面按当前语言拼文案；不足一分钟时 minutes 为 0。 */
export function waitElapsedParts(ms: number): { minutes: number; seconds: number } {
	const total = Math.max(0, Math.floor(ms / 1000));
	return { minutes: Math.floor(total / 60), seconds: total % 60 };
}

/** 已等待的总秒数，供 data 属性与测试断言使用；负数按 0 处理，不出现负秒。 */
export function waitElapsedSeconds(ms: number): number {
	return Math.max(0, Math.floor(ms / 1000));
}
