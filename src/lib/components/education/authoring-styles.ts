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
