<script lang="ts">
	import { navigateTableRow } from '$lib/utils/education-navigation';
	import type { Writable } from 'svelte/store';
	import type { i18n as i18nType } from 'i18next';
	import { getContext, onDestroy, onMount } from 'svelte';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { get } from 'svelte/store';
	import { toast } from 'svelte-sonner';

	import {
		generateChallengeInsight,
		getTeacherAssignment,
		getTeacherDashboard
	} from '$lib/apis/education';
	import type { ChallengeInsight } from '$lib/apis/education';
	import { getRewriteLevelLabel, resolveErrorMessage } from '$lib/utils/education';
	import { educationNotificationSummary, models } from '$lib/stores';
	import TeacherPageShell from '$lib/components/education/TeacherPageShell.svelte';
	import LoadingState from '$lib/components/education/LoadingState.svelte';
	import EduEvidenceDisclaimer from '$lib/components/education/EduEvidenceDisclaimer.svelte';
	import EduEmpty from '$lib/components/education/EduEmpty.svelte';
	import EduRiskBadges from '$lib/components/education/EduRiskBadges.svelte';
	import RevisionOverviewCell from '$lib/components/education/RevisionOverviewCell.svelte';
	import {
		RW_BTN_SECONDARY,
		RW_LINK,
		RW_PANEL_HEADER,
		RW_PAPER_SHEET,
		RW_STATE_ERROR,
		RW_STATE_MUTED,
		RW_SUBCARD,
		RW_TABLE_HEAD,
		RW_TABLE_ROW
	} from '$lib/components/education/authoring-styles';
	import { assignmentTabs } from '$lib/components/education/teacher-nav';
	import { isRevision } from '$lib/utils/task-types';

	// 这一页是「单份作业」的分析,此前标题写成「班级概览」。风险只在逐份提交上出现,
	// 不再做全班加总(加总看不出是谁);逐人卡片改成能排序的表,和提交列表各司其职:
	// 提交列表管「批到哪了」,这里管「这份作业大家是怎么写出来的」。

	const i18n = getContext<Writable<i18nType>>('i18n');
	const t = (key: string, options?: Record<string, unknown>) => get(i18n).t(key, options);

	const assignmentId = $page.params.assignmentId;

	let dashboard = null;
	let assignmentTitle = '';
	let taskMode = 'from_scratch';
	let loadError = '';
	let destroyed = false;
	let unsubscribeNotifications;
	let notificationsInitialized = false;
	let insight: ChallengeInsight | null = null;
	let insightLoading = false;

	type SortKey =
		| 'student'
		| 'typed'
		| 'inserted'
		| 'pasted'
		| 'external'
		| 'prompts'
		| 'signals'
		| 'revision';
	let sortKey: SortKey = 'signals';
	let sortDesc = true;

	const COLUMNS: Array<{ key: SortKey; label: string; numeric: boolean }> = [
		{ key: 'student', label: 'Student', numeric: false },
		{ key: 'typed', label: 'Typed', numeric: true },
		{ key: 'inserted', label: 'AI inserted', numeric: true },
		{ key: 'pasted', label: 'AI pasted', numeric: true },
		{ key: 'prompts', label: 'Prompts', numeric: true },
		{ key: 'signals', label: 'Process Signals', numeric: true }
	];
	// 修订初稿作业里 AI 不往正文里插字(只在对话里提问)，那两列永远是 0；
	// 换成外部粘贴和修改清单。
	const REVISE_COLUMNS: Array<{ key: SortKey; label: string; numeric: boolean }> = [
		{ key: 'student', label: 'Student', numeric: false },
		{ key: 'typed', label: 'Typed', numeric: true },
		{ key: 'external', label: 'External paste', numeric: true },
		{ key: 'prompts', label: 'Prompts', numeric: true },
		{ key: 'signals', label: 'Process Signals', numeric: true },
		{ key: 'revision', label: '修订记录', numeric: true }
	];
	$: isReviseDraft = isRevision(taskMode);
	$: columns = isReviseDraft ? REVISE_COLUMNS : COLUMNS;
	$: firstRead = dashboard?.distributions?.first_read ?? null;
	// 修订初稿作业没有站内导入，改写分布多半是空的，空就不摆这张卡。
	$: showRewrite = !(isReviseDraft && rewriteLevels.every(([, count]) => count === 0));

	const signalScore = (item) =>
		(item.risk_summary?.suspected_unmarked_import_count ?? 0) * 1000 +
		(item.risk_summary?.burst_count ?? 0);

	const sortValue = (item, key: SortKey) => {
		switch (key) {
			case 'student':
				return item.student_name ?? '';
			case 'typed':
				return item.source_stats.user_typed_chars ?? 0;
			case 'inserted':
				return item.source_stats.ai_inserted_chars ?? 0;
			case 'pasted':
				return item.source_stats.ai_pasted_chars ?? 0;
			case 'external':
				return item.risk_summary?.external_paste_chars ?? 0;
			case 'revision':
				// 说改了却原句未动、终稿与初稿相同的排前面，再按要改项数。
				return (
					(item.revision_overview?.unchanged_from_draft ? 10000 : 0) +
					(item.revision_overview?.claimed_untouched ?? 0) * 100 +
					(item.revision_overview?.problem_count ?? 0)
				);
			case 'prompts':
				return item.prompt_count ?? 0;
			default:
				return signalScore(item);
		}
	};

	const setSort = (key: SortKey) => {
		if (sortKey === key) {
			sortDesc = !sortDesc;
		} else {
			sortKey = key;
			sortDesc = key !== 'student';
		}
	};

	$: rewriteLevels = Object.entries(
		(dashboard?.distributions?.rewrite_levels ?? {}) as Record<string, number>
	);
	$: rewriteTotal = Math.max(
		1,
		rewriteLevels.reduce((sum, [, count]) => sum + count, 0)
	);
	$: flagged = (dashboard?.items ?? [])
		.filter((item) => signalScore(item) > 0)
		.sort((a, b) => signalScore(b) - signalScore(a))
		.slice(0, 5);
	$: sortedItems = [...(dashboard?.items ?? [])].sort((a, b) => {
		const left = sortValue(a, sortKey);
		const right = sortValue(b, sortKey);
		const order =
			typeof left === 'string'
				? left.localeCompare(right as string)
				: (left as number) - (right as number);
		return sortDesc ? -order : order;
	});

	// 只有这一处班级分析会调模型，所以由教师点了才生成，不挂在看板加载上——
	// 挂上去就等于每打开一次看板烧一次调用。
	const loadInsight = async () => {
		const modelId = $models[0]?.id;
		if (!modelId) {
			toast.error(t('Pick a model before generating the analysis.'));
			return;
		}
		insightLoading = true;
		try {
			insight = await generateChallengeInsight(localStorage.token, assignmentId, modelId);
		} catch (error) {
			toast.error(resolveErrorMessage(error, t));
		} finally {
			insightLoading = false;
		}
	};

	// 分析结果要能直接变成下一轮的教学配置，否则它只是一张看完就走的图表。
	// 复用既有的「以此为模板新建」流程：连同 rubric 一起带过去，焦点才有意义。
	const useAsNextFocus = (focusKey: string) => {
		goto(
			`/teacher/assignments/new?from=${assignmentId}` +
				`&challengeFocus=${encodeURIComponent(focusKey)}`
		);
	};

	const loadDashboard = async () => {
		try {
			dashboard = await getTeacherDashboard(localStorage.token, assignmentId);
			loadError = '';
		} catch (error) {
			loadError = resolveErrorMessage(error, t);
			toast.error(loadError);
		}
	};

	onMount(async () => {
		getTeacherAssignment(localStorage.token, assignmentId)
			.then((item) => {
				assignmentTitle = item?.assignment?.title ?? '';
				taskMode = item?.assignment?.task_mode ?? 'from_scratch';
			})
			.catch(() => {});
		await loadDashboard();
		if (destroyed) return;
		// 收到教学通知(如新提交)时后台刷新
		unsubscribeNotifications = educationNotificationSummary.subscribe(() => {
			if (!notificationsInitialized) {
				notificationsInitialized = true;
				return;
			}
			loadDashboard();
		});
	});

	onDestroy(() => {
		destroyed = true;
		unsubscribeNotifications?.();
	});
</script>

<TeacherPageShell
	crumbs={[{ label: $i18n.t('Assignments'), href: '/teacher/assignments' }]}
	title={assignmentTitle}
	tabs={assignmentTabs(assignmentId)}
>
	{#if dashboard}
		<div class="mx-auto max-w-6xl space-y-5 px-4 py-5">
			{#if dashboard.items.length === 0}
				<div class={RW_STATE_MUTED}>{$i18n.t('No submissions yet.')}</div>
			{:else}
				{#if firstRead}
					<section class="{RW_PAPER_SHEET} overflow-hidden">
						<div class={RW_PANEL_HEADER}>
							<div>
								<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
									{$i18n.t('First read-through across the class')}
								</h2>
								<!-- 每个评分维度：第一次通读判了多少人要改，这些人提交时怎么交代的。按人数，每人取最新一轮。 -->
								<div class="mt-0.5 text-xs text-[#647084] dark:text-gray-400">
									{$i18n.t('{{count}} submissions with a revision list', {
										count: firstRead.submission_count
									})}{#if firstRead.unchanged_from_draft_count > 0}
										· {$i18n.t('{{count}} final drafts are the same as the first draft', {
											count: firstRead.unchanged_from_draft_count
										})}{/if}
								</div>
							</div>
						</div>
						<div class="overflow-x-auto">
							<table class="w-full min-w-[40rem] text-sm">
								<thead class={RW_TABLE_HEAD}>
									<tr>
										<th class="px-4 py-2.5 font-medium">{$i18n.t('Criterion')}</th>
										<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('To fix')}</th>
										<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Could improve')}</th>
										<th class="px-4 py-2.5 text-right font-medium">{$i18n.t('Meets')}</th>
										<th class="px-4 py-2.5 font-medium"
											>{$i18n.t('How the "to fix" ones were handled')}</th
										>
									</tr>
								</thead>
								<tbody>
									{#each firstRead.criteria as row (row.criterion_key)}
										<tr class={RW_TABLE_ROW}>
											<td class="px-4 py-2.5 font-medium text-[#253448] dark:text-gray-100">
												{row.label}
											</td>
											<td class="px-4 py-2.5 text-right font-medium tabular-nums">
												{row.statuses.problem}
											</td>
											<td class="px-4 py-2.5 text-right tabular-nums text-[#647084]">
												{row.statuses.minor}
											</td>
											<td class="px-4 py-2.5 text-right tabular-nums text-[#647084]">
												{row.statuses.ok}
											</td>
											<td class="px-4 py-2.5 text-xs text-[#4A596D] dark:text-gray-300">
												{#if row.statuses.problem > 0}
													{$i18n.t('revised {{revised}} · partly {{partly}} · kept {{kept}}', {
														revised: row.decisions.revised,
														partly: row.decisions.partly,
														kept: row.decisions.kept
													})}
													{#if row.claimed_untouched > 0}
														<span class="text-[#647084]">
															· {$i18n.t('{{count}} marked revised, sentence unchanged', {
																count: row.claimed_untouched
															})}
														</span>
													{/if}
													{#if row.statuses.deferred > 0}
														<span class="text-[#647084]">
															· {$i18n.t('{{count}} never got the deferred check', {
																count: row.statuses.deferred
															})}
														</span>
													{/if}
												{:else}
													<span class="text-gray-300 dark:text-gray-600">—</span>
												{/if}
											</td>
										</tr>
									{/each}
								</tbody>
							</table>
						</div>
					</section>
				{/if}

				{#if dashboard.distributions?.challenge}
					{@const challenge = dashboard.distributions.challenge}
					<section class="{RW_PAPER_SHEET} overflow-hidden">
						<div class={RW_PANEL_HEADER}>
							<div>
								<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
									{$i18n.t('Where the class did not hold up')}
								</h2>
								<!--
									来源占比回答「他用了多少 AI」，这一块回答「这个班普遍在哪个维度上站不住」。
									数据是服务端两份快照比对得出的，不是客户端上报，所以这里不挂
									EduEvidenceDisclaimer。
								-->
								<div class="mt-0.5 text-xs text-[#647084] dark:text-gray-400">
									{$i18n.t('{{completed}} finished the read-through · {{skipped}} skipped it', {
										completed: challenge.completed_students,
										skipped: challenge.skipped_students
									})}
								</div>
							</div>
						</div>

						<div class="p-4 sm:p-5">
							{#if challenge.below_sample_threshold}
								<div class="mb-3 text-xs text-amber-600 dark:text-amber-400">
									{$i18n.t(
										'Fewer than {{threshold}} students finished — read these as individual cases, not a class pattern.',
										{ threshold: challenge.sample_threshold }
									)}
								</div>
							{/if}

							<div class="space-y-2.5">
								{#each challenge.criteria as row (row.focus_key)}
									<div
										class="{RW_SUBCARD} flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3"
									>
										<!-- 给一句能直接拿去讲评的话，不是三个裸数字。 -->
										<div class="text-sm text-[#253448] dark:text-gray-200">
											{$i18n.t(
												'{{label}}: {{challenged}} challenged, {{unresolved}} did not hold up, {{unchanged}} of them left the sentence untouched',
												{
													label: row.label,
													challenged: row.challenged,
													unresolved: row.unresolved,
													unchanged: row.unresolved_unchanged
												}
											)}
										</div>
										<button
											type="button"
											class={RW_LINK}
											on:click={() => useAsNextFocus(row.focus_key)}
										>
											{$i18n.t('Use as next challenge focus')}
										</button>
									</div>
								{/each}
							</div>

							<div class="mt-4 border-t border-[#E5EAF0] pt-3.5 dark:border-gray-800">
								{#if insight === null}
									<button
										type="button"
										class={RW_BTN_SECONDARY}
										disabled={insightLoading}
										on:click={loadInsight}
									>
										{insightLoading
											? $i18n.t('Generating...')
											: $i18n.t('Group these into argument patterns')}
									</button>
								{:else if insight.below_threshold}
									<!-- 样本不足就明说，不显示半成品结论：几条文本归纳出的「类型」是噪声。 -->
									<div class="text-xs text-[#647084] dark:text-gray-400">
										{$i18n.t(
											'Only {{count}} students finished — {{threshold}} are needed before grouping means anything.',
											{ count: insight.sample_size, threshold: insight.threshold }
										)}
									</div>
								{:else if insight.categories.length === 0}
									<div class="text-xs text-[#647084] dark:text-gray-400">
										{$i18n.t('No shared pattern came out of this round.')}
									</div>
								{:else}
									<div class="space-y-3">
										{#each insight.categories as category (category.name)}
											<div>
												<div class="text-sm font-medium text-[#253448] dark:text-gray-100">
													{category.name}
													<span class="ml-1.5 text-xs font-normal text-[#647084]">
														{$i18n.t('{{hits}} occurrences', { hits: category.hits })}
													</span>
												</div>
												{#if category.advice}
													<div class="mt-0.5 text-xs text-[#4A596D] dark:text-gray-300">
														{category.advice}
													</div>
												{/if}
												{#each category.samples as sample}
													<div
														class="mt-1 border-l-2 border-[#DCE2E9] pl-3 text-xs text-[#647084] dark:border-gray-700 dark:text-gray-400"
													>
														{sample}
													</div>
												{/each}
											</div>
										{/each}
									</div>
									<!-- 样例已脱敏，教师可以直接念给全班听。 -->
									<div class="mt-3 text-xs text-[#647084]">
										{$i18n.t('Samples carry no student identity — safe to read out in class.')}
									</div>
								{/if}
							</div>
						</div>
					</section>
				{/if}

				{#if showRewrite || flagged.length > 0}
					<div
						class="grid gap-5 {flagged.length > 0 && showRewrite
							? 'lg:grid-cols-[0.9fr_1.1fr]'
							: ''}"
					>
						{#if showRewrite}
							<section class="{RW_PAPER_SHEET} overflow-hidden">
								<div class={RW_PANEL_HEADER}>
									<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
										{$i18n.t('Rewrite Distribution')}
									</h2>
								</div>
								<div class="p-4 sm:p-5">
									{#if rewriteLevels.every(([, count]) => count === 0)}
										<EduEmpty>{$i18n.t('No tracked import segments yet.')}</EduEmpty>
									{:else}
										<div class="space-y-3">
											{#each rewriteLevels as [level, count]}
												<div>
													<div
														class="mb-1 flex items-center justify-between text-sm text-[#253448] dark:text-gray-300"
													>
														<span>{getRewriteLevelLabel(level, t)}</span>
														<span class="tabular-nums">{count}</span>
													</div>
													<div class="h-2 rounded-full bg-[#EEF1F5] dark:bg-gray-800">
														<div
															class="h-2 rounded-full bg-[#20406A] dark:bg-sky-400"
															style={`width: ${(count / rewriteTotal) * 100}%`}
														></div>
													</div>
												</div>
											{/each}
										</div>
									{/if}
								</div>
							</section>
						{/if}

						{#if flagged.length > 0}
							<section class="{RW_PAPER_SHEET} overflow-hidden">
								<div class={RW_PANEL_HEADER}>
									<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
										{$i18n.t('Look at these first')}
									</h2>
								</div>
								<div class="p-4 sm:p-5">
									<EduEvidenceDisclaimer class="mb-3.5" />
									<div class="space-y-2">
										{#each flagged as item}
											<a
												href={`/teacher/submissions/${item.submission_id}`}
												class="{RW_SUBCARD} flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-sm transition hover:border-[#20406A]/50 dark:hover:border-gray-600"
											>
												<span class="font-medium text-[#253448] dark:text-gray-100"
													>{item.student_name}</span
												>
												<EduRiskBadges summary={item.risk_summary} />
											</a>
										{/each}
									</div>
								</div>
							</section>
						{/if}
					</div>
				{/if}

				<div class="{RW_PAPER_SHEET} overflow-hidden">
					<div class={RW_PANEL_HEADER}>
						<h2 class="text-sm font-semibold text-[#15314E] dark:text-gray-100">
							{$i18n.t('How each submission was written')}
						</h2>
					</div>
					<div class="overflow-x-auto">
						<table class="w-full min-w-[44rem] text-sm">
							<thead class={RW_TABLE_HEAD}>
								<tr>
									{#each columns as column}
										<th
											class="px-4 py-2.5 font-medium {column.numeric && column.key !== 'signals'
												? 'text-right'
												: ''}"
											aria-sort={sortKey === column.key
												? sortDesc
													? 'descending'
													: 'ascending'
												: 'none'}
										>
											<button
												type="button"
												class="inline-flex items-center gap-1 hover:text-[#20406A] dark:hover:text-gray-100"
												on:click={() => setSort(column.key)}
											>
												{$i18n.t(column.label)}
												{#if sortKey === column.key}
													<span aria-hidden="true">{sortDesc ? '↓' : '↑'}</span>
												{/if}
											</button>
										</th>
									{/each}
									<th class="px-4 py-2.5 font-medium">{$i18n.t('Reflection')}</th>
								</tr>
							</thead>
							<tbody>
								{#each sortedItems as item (item.submission_id)}
									<tr
										class="cursor-pointer {RW_TABLE_ROW}"
										on:click={(event) =>
											navigateTableRow(event, `/teacher/submissions/${item.submission_id}`)}
									>
										<td class="px-4 py-3 font-medium">
											<a
												href={`/teacher/submissions/${item.submission_id}`}
												class="text-[#253448] hover:text-[#20406A] hover:underline dark:text-gray-100 dark:hover:text-sky-300"
											>
												{item.student_name}
											</a>
										</td>
										<td class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200"
											>{item.source_stats.user_typed_chars ?? 0}</td
										>
										{#if isReviseDraft}
											<td
												class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200"
											>
												{item.risk_summary?.external_paste_chars ?? 0}
											</td>
										{:else}
											<td
												class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200"
												>{item.source_stats.ai_inserted_chars ?? 0}</td
											>
											<td
												class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200"
												>{item.source_stats.ai_pasted_chars ?? 0}</td
											>
										{/if}
										<td class="px-4 py-3 text-right tabular-nums text-[#253448] dark:text-gray-200">
											{item.prompt_count}
										</td>
										<td class="px-4 py-3">
											{#if signalScore(item) > 0}
												<EduRiskBadges summary={item.risk_summary} />
											{:else}
												<span class="text-gray-300 dark:text-gray-600">—</span>
											{/if}
										</td>
										{#if isReviseDraft}
											<td class="px-4 py-3">
												<RevisionOverviewCell overview={item.revision_overview} />
											</td>
										{/if}
										<td class="px-4 py-3 text-[#4A596D] dark:text-gray-300">
											{item.has_reflection ? $i18n.t('Yes') : $i18n.t('No')}
										</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				</div>
			{/if}
		</div>
	{:else if loadError}
		<div class="mx-auto max-w-3xl px-4 py-12">
			<div class={RW_STATE_ERROR}>{loadError}</div>
		</div>
	{:else}
		<LoadingState messageKey="Loading dashboard..." />
	{/if}
</TeacherPageShell>
