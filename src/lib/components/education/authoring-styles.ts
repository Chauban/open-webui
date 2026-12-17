export const RW_CANVAS_BG = 'bg-[#FAF8F4] dark:bg-gray-950';

export const RW_PAPER_SHEET =
	'rounded-xl border border-[#DCE2E9] bg-white shadow-[0_1px_2px_rgba(21,49,78,0.04)] dark:border-gray-800 dark:bg-gray-900';

export const RW_SUBCARD =
	'rounded-lg border border-[#E5EAF0] bg-[#FAFBFD] dark:border-gray-800 dark:bg-gray-850/60';

export const RW_WARM_STRIP =
	'rounded-lg border border-[#E5DEC9] bg-[#F7F3EA]/75 dark:border-gray-700 dark:bg-gray-850/80';

export const RW_FIELD =
	'rounded-lg border border-[#CFD7E2] bg-white px-3 py-2 text-sm text-[#253448] outline-none transition placeholder:text-gray-400 focus:border-[#20406A] focus:ring-2 focus:ring-[#20406A]/12 disabled:bg-gray-50 disabled:opacity-60 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-100 dark:placeholder:text-gray-500 dark:focus:border-sky-400 dark:focus:ring-sky-400/15';

export const RW_FIELD_SM =
	'rounded-lg border border-[#CFD7E2] bg-white px-2.5 py-1.5 text-xs text-[#253448] outline-none transition placeholder:text-gray-400 focus:border-[#20406A] focus:ring-2 focus:ring-[#20406A]/12 disabled:bg-gray-50 disabled:opacity-60 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-100 dark:placeholder:text-gray-500 dark:focus:border-sky-400';

export const RW_BTN_PRIMARY =
	'inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#20406A] px-4 py-2 text-sm font-medium text-white shadow-2xs transition hover:bg-[#15314E] disabled:cursor-not-allowed disabled:opacity-45 dark:bg-sky-500 dark:text-gray-950 dark:hover:bg-sky-400';

export const RW_BTN_PRIMARY_SM =
	'inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#20406A] px-3.5 py-1.5 text-xs font-medium text-white shadow-2xs transition hover:bg-[#15314E] disabled:cursor-not-allowed disabled:opacity-45 dark:bg-sky-500 dark:text-gray-950 dark:hover:bg-sky-400';

export const RW_BTN_SECONDARY =
	'inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#CFD7E2] bg-white px-3.5 py-1.5 text-xs font-medium text-[#253448] transition hover:border-[#20406A]/50 hover:bg-[#F7F3EA]/50 disabled:cursor-not-allowed disabled:opacity-45 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-200 dark:hover:bg-gray-800';

export const rwChoiceClass = (active: boolean, compact = false) =>
	`inline-flex items-center gap-1.5 rounded-lg border font-medium transition disabled:cursor-not-allowed disabled:opacity-45 ${
		compact ? 'px-2.5 py-1 text-xs' : 'px-3 py-1.5 text-xs sm:text-sm'
	} ${
		active
			? 'border-[#20406A] bg-[#20406A] text-white dark:border-sky-400 dark:bg-sky-500 dark:text-gray-950'
			: 'border-[#CFD7E2] bg-white text-[#253448] hover:border-[#20406A]/50 hover:bg-[#F7F3EA]/45 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-200 dark:hover:border-gray-500'
	}`;

export const RW_SECTION_BADGE =
	'inline-flex h-5 min-w-5 shrink-0 items-center justify-center rounded-md bg-[#20406A]/10 px-1.5 text-[11px] font-semibold tabular-nums text-[#20406A] dark:bg-sky-500/15 dark:text-sky-300';

export const RW_LABEL = 'block text-xs font-medium text-[#4A596D] dark:text-gray-300';

export const RW_BTN_DANGER_SM =
	'inline-flex items-center justify-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-600 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-45 dark:border-rose-900/70 dark:bg-gray-850 dark:text-rose-400 dark:hover:bg-rose-950/40';

export const RW_LINK =
	'inline-flex items-center gap-1 text-xs font-medium text-[#20406A] transition hover:text-[#15314E] hover:underline dark:text-sky-400 dark:hover:text-sky-300';

export const RW_FILTER_FIELD =
	'rounded-lg border border-[#CFD7E2] bg-white px-2.5 py-1.5 text-xs sm:text-sm text-[#253448] outline-none transition placeholder:text-gray-400 focus:border-[#20406A] focus:ring-2 focus:ring-[#20406A]/12 dark:border-gray-700 dark:bg-gray-850 dark:text-gray-100 dark:placeholder:text-gray-500 dark:focus:border-sky-400';

export const rwSegmentTab = (active: boolean) =>
	`rounded-md px-3 py-1.5 text-xs sm:text-sm font-medium transition ${
		active
			? 'bg-[#20406A] text-white shadow-2xs dark:bg-sky-500 dark:text-gray-950'
			: 'text-[#4A596D] hover:bg-white/80 hover:text-[#20406A] dark:text-gray-300 dark:hover:bg-gray-800 dark:hover:text-white'
	}`;

const FILTER_TOGGLE_TONES = {
	rose: 'border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300',
	amber:
		'border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-300',
	sky: 'border-sky-300 bg-sky-50 text-sky-700 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-300'
};

export const rwFilterToggle = (active: boolean, tone: keyof typeof FILTER_TOGGLE_TONES = 'rose') =>
	`rounded-lg border px-3 py-1.5 text-xs sm:text-sm font-medium transition ${
		active
			? FILTER_TOGGLE_TONES[tone]
			: 'border-[#CFD7E2] bg-white text-[#4A596D] hover:border-[#20406A]/45 hover:text-[#20406A] dark:border-gray-700 dark:bg-gray-850 dark:text-gray-300 dark:hover:border-gray-500'
	}`;

export const RW_TABLE_HEAD =
	'border-b border-[#E5EAF0] bg-[#FAF8F4] text-left text-[11px] font-medium text-[#647084] dark:border-gray-800 dark:bg-gray-850/80 dark:text-gray-400';

export const RW_TABLE_ROW =
	'border-t border-[#EEF1F5] transition hover:bg-[#FAF8F4]/80 dark:border-gray-800/80 dark:hover:bg-gray-800/50';

export const RW_PANEL_HEADER =
	'flex flex-wrap items-center justify-between gap-2 border-b border-[#E5EAF0] px-4 py-3 dark:border-gray-800';

export const RW_STATE_MUTED =
	'rounded-xl border border-[#DCE2E9] bg-white px-5 py-8 text-center text-sm text-[#647084] shadow-[0_1px_2px_rgba(21,49,78,0.03)] dark:border-gray-800 dark:bg-gray-900 dark:text-gray-400';

export const RW_STATE_ERROR =
	'rounded-xl border border-rose-200 bg-rose-50/90 px-4 py-3.5 text-sm text-rose-700 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-300';
