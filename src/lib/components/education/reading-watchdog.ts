/**
 * 阅读锁定看门狗：锁定期间超过阈值没有任何进展，就判定「可能卡住」，把恢复控件交回给学生。
 * 阈值必须大于一次合法初读的最长耗时：ONE_SHOT_RETRY 的 sock_read=90、deadline=120，
 * 一次读完响应最坏约 180 秒才报错，所以取 180 秒，避免把健康的长阅读误判成卡住。
 */
export const READING_STALL_MS = 180_000;

export type ReadingWatchdog = {
	/** 有新进展（阅读状态变化）或刚进入锁定时调用，重新计时。 */
	progress: () => void;
	/** 锁定解除或组件销毁时调用，停止计时。 */
	stop: () => void;
	/** 是否仍在计时（触发 onStall 之后为 false）。 */
	isArmed: () => boolean;
};

export function createReadingWatchdog(
	onStall: () => void,
	thresholdMs = READING_STALL_MS
): ReadingWatchdog {
	let timer: ReturnType<typeof setTimeout> | null = null;
	const clear = () => {
		if (timer !== null) {
			clearTimeout(timer);
			timer = null;
		}
	};
	// 触发后句柄必须清空：isArmed() 要如实反映「已经不再计时」，恢复动作才能据此重新武装。
	const fire = () => {
		timer = null;
		onStall();
	};
	return {
		progress() {
			clear();
			timer = setTimeout(fire, thresholdMs);
		},
		/** 是否仍在计时；触发 onStall 之后为 false，恢复动作要显式调用 progress() 重新计时。 */
		isArmed() {
			return timer !== null;
		},
		stop: clear
	};
}
