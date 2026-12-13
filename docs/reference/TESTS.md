# Tests (Flotilla)

195 tests in 21 files, in plain words. Generated from each test's docstring by `scripts/make_tests_doc.py`; to change a line, edit the docstring and rerun the script. `tests/test_tests_doc.py` fails if a test is missing here or a line is out of date. The Gaps section at the end is written by hand.

## [tests/test_error_stages.py](../../tests/test_error_stages.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_correct_is_none` | Checks that a right final answer gets stage none, whatever else happened. | right answers counted as errors in the stage table. |
| `test_timeout_or_oom` | Checks that a question whose every sample crashed with a timeout or out-of-memory error, and so has no answer, is timeout_or_oom. | crashes counted as the model's format failures. |
| `test_token_cap_and_format_parse_failure` | Checks that no final answer is token_cap when a call stopped at the token limit, and format_parse_failure otherwise; both are live stages. | answers cut at max_tokens mixed with answers that ended without the JSON block. |
| `test_verifier_false_reject` | Checks that a right first answer rejected by the verifier, followed by a wrong retry, is verifier_false_reject. | the verifier's wrong rejection being blamed on the model's reasoning. |
| `test_vote_wrong_and_tie_flag` | Checks that a wrong vote winner when some sample was right is vote_wrong, and that five different answers set the vote_tie flag. | a lost right sample counted as a reasoning error. |
| `test_router_wrong_model` | Checks that with two solver models, a winner from the model whose samples were all wrong is router_wrong_model. | losing to the other model being reported as an ordinary vote loss. |
| `test_retrieval_miss_only_on_memory_routes_with_evidence_missing` | Checks that a wrong Memory-route answer is retrieval_miss when no gold evidence was shown, reasoning_error when it was, and never retrieval_miss on an abstention question. | blaming retrieval for a question with nothing to retrieve, or for a miss with the evidence in hand. |
| `test_verifier_false_accept_needs_a_correctness_check` | Checks that a wrong answer accepted after a correctness check (public tests, constraints, LLM check) is verifier_false_accept, while one accepted after a form-only check is reasoning_error. | blaming the verifier for maths answers it can only check for form. |
| `test_reasoning_error_and_ungraded_samples` | Checks that all samples wrong with nothing else to blame is reasoning_error, and that samples no grader can judge set samples_ungraded instead of vote_wrong. | a LongMemEval vote called right or wrong on samples nobody judged. |
| `test_flags_and_stage_lists` | Checks the tool_error and retrieval_fallback flags, and that every stage the tagger returns is in the rule list, with only gold-free stages marked live. | a stage name drifting from trace.py's ERROR_STAGES, or a gold-dependent stage offered to flotilla-deploy. |

## [tests/test_error_subtypes.py](../../tests/test_error_subtypes.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_subtype_reply_parsing_never_guesses` | Checks that the classifier reply's JSON gives the sub-type and reason, and that an unknown or missing sub-type is recorded as unparsed. | a malformed Haiku reply silently counted as "other" or as a real sub-type. |
| `test_subtype_prompt_shows_question_gold_answer_and_facts` | Checks that the fixed prompt is filled with the question, gold, answer and facts, that long text is cut with a mark, and that code and instruction golds are described rather than left empty. | the classifier judging without the facts shown, or an empty gold on code and instruction questions. |

## [tests/test_forced_routes.py](../../tests/test_forced_routes.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_forced_route_names_its_tool_on_the_first_call_only` | Checks that a forced route sends tool_choice naming its tool on the first call, plain tools afterwards and no tools on the last round, and adds the forced-tool wording to the system message. | "required" (any tool) instead of the named tool, or a forced choice repeated on every round. |
| `test_reasoning_is_sent_back_across_tool_rounds` | Checks that the assistant turn sent after a tool round carries that round's reasoning, and that keep_reasoning false leaves it out. | Qwen restarting its thinking after every tool result (run-04's Deep+Tools and Vote+Tools). |
| `test_interpreter_error_reaches_qwen_and_the_trace` | Checks that a failing python_exec program's error text is in the tool message Qwen gets next and in the trace's detail field. | errors Qwen could not read, or a trace that hides why a tool call failed. |
| `test_self_check_pass_stops_after_one_check` | Checks that F40 runs a check with python_exec forced and thinking off, and stops when the program prints CHECK PASS, keeping the answer. | revisions after a passing check, or a check run with thinking on. |
| `test_self_check_fail_revises_and_unchanged_answer_stops` | Checks that a failing check leads to a revision that sees the program and its output, that a changed answer is checked again, and that an unchanged answer stops (CRITIC's rule). | endless check-revise loops, or a revision that never sees why the check failed. |
| `test_self_check_error_is_a_fail_and_three_rounds_at_most` | Checks that a check program that raises counts as a fail with its error shown to the revision, and that the loop stops after three rounds. | a crashing check read as a pass, or more than three check-revise rounds. |
| `test_check_verdict_reads_the_last_check_line` | Checks that only a final CHECK PASS line passes, and that no line, a FAIL, or PASS followed by FAIL does not. | a program that prints PASS early and fails later being taken as a pass. |
| `test_ground_truth_grading_uses_open_instruct_rules` | Checks that instruction answers are graded by the question's RLVR-IFeval ground-truth rule (open-instruct's function), that string options are split before the choice check, and that a JSON-format rule is met by the loop. | the old regex grader that found a rule in only 106 of 236 questions, or a choice check that passes any answer. |
| `test_label_grader_prefers_ground_truth` | Checks that the label grader uses an instruction item's ground_truth when it has one and the old regex otherwise. | the relabel still grading instructions with the regex, or old labels changing meaning. |
| `test_rule_list_parsing_drops_unknown_ids_and_bad_arguments` | Checks that constraint_check v2 keeps listed rules whose ID and arguments build an official checker, drops unknown IDs and bad arguments, and checks a draft with the official checkers. | a hallucinated rule ID or argument crashing the check or being counted as met. |
| `test_constrained_response_dropped_on_multiple_choice` | Checks that the rules step drops constrained_response on a multiple-choice question (science_mc, options A-E), logs it under dropped and caches the filtered list. | the answer step obeying "My answer is yes/no/maybe" on MMLU-Pro, skipping its reasoning and guessing (2026-12-11: 89% -> 73%). |
| `test_constrained_response_kept_on_instruction_questions` | Checks that constrained_response stays on an instruction question, even one quoting lettered options (rlvrif-2926), and on a question with no options. | the multiple-choice fix removing a rule an instruction question is graded on. |
| `test_listed_options_finds_the_run_after_roman_numerals` | Checks the option detector: A-E lines, (A) lines, a run after roman-numeral statements (mmlupro-10622), and none for plain text or a lone A. line. | MMLU-Pro questions with I. II. III. statements escaping the fix. |
| `test_rules_step_reads_the_question_not_the_retry_note` | Checks that after a verifier retry, constraint_check (v2 rules step and v1 checker) reads the original question, not the retry note. | the rules step listing rules for "Your previous answer was wrong..." (mmlupro-12046 via the API, 2026-12-11). |

## [tests/test_formats.py](../../tests/test_formats.py)

Format tests for every dataset Flotilla converts (LongMemEval has its own, tests/test_longmemeval.py).

| Test | What it checks | Guards against |
|---|---|---|
| `test_math_benchmarks` | Checks that GSM8K, MATH-500 and AIME items keep the dataset's ID, question and gold, with the GSM8K gold taken after #### and commas removed. | a GSM8K gold that keeps the worked solution or a thousands comma, so a right answer is graded wrong. |
| `test_gpqa_options_shuffled_but_complete` | Checks that each GPQA item has the four original options in some order and that the gold letter points at the correct answer. | a shuffle that drops an option or leaves the gold letter pointing at a wrong answer. |
| `test_ifeval_keeps_instructions` | Checks that IFEval items keep the prompt, the key-based ID, the instruction ID list and their kwargs unchanged. | IFEval items losing the instruction list or kwargs the ifeval scorer needs to grade them. |
| `test_vision_benchmarks_keep_images_and_options` | Checks that MMMU items keep every image, option and answer letter, and OCRBench items keep the image, a gold list and the OCR type. | a vision item with a missing image, or an MMMU multiple-choice question whose lettered options differ from the dataset. |
| `test_lcb_keeps_every_test` | Checks that LiveCodeBench items keep all public and private tests, give public tests only for stdin problems, and show starter code. | a code item graded on fewer tests than the dataset has, or a function problem shown without its starter code. |
| `test_ruler_items_and_round_trip` | Checks that exported RULER 32k and 64k items have a list of gold strings and the ruler_substring scorer, and rebuild exactly from the lm-eval instance. | a RULER item whose ID, gold list or token count no longer matches what export_ruler.ruler_item produces. |
| `test_pool_sources_round_trip` | Checks that every router pool source (GSM8K, MATH, AIME, MMLU-Pro, IFEval-like, LiveCodeBench) keeps the raw row's ID, question, gold and tests. | MMLU-Pro rows cut to four options instead of up to ten, or a MATH gold not taken from the boxed answer. |
| `test_strategy_label_items_round_trip` | Checks that strategy label items built from pool rows keep the pool ID, task, task type and source, with no gold and the router_label scorer. | a label item carrying its gold in the item file, or an ID that no longer matches the pool row it is graded against. |

## [tests/test_grader_sanity.py](../../tests/test_grader_sanity.py)

The grader sanity check (user, 2026-11-26): known right and wrong answers are graded before any grading run, and a

| Test | What it checks | Guards against |
|---|---|---|
| `test_cases_cover_math_and_instruction_both_ways` | Checks that the sanity cases hold a known-right and a known-wrong answer for both math and instruction questions. | a check that only tests one direction, so a grader that marks everything wrong (or right) passes. |
| `test_broken_math_checker_stops_the_run` | Checks that a math checker that cannot import sympy makes assert_grader_sane raise and name the cause. | the 2026-11-26 regrade where every math answer was silently graded wrong on a login node. |
| `test_working_grader_passes` | Checks that a grader giving every expected verdict passes and the check reports how many cases it ran. | a sanity check that stops good runs, so people learn to skip it. |

## [tests/test_label_merge.py](../../tests/test_label_merge.py)

The LongMemEval label merge's verdict checks (flotilla/routers/strategy_labels.py).

| Test | What it checks | Guards against |
|---|---|---|
| `test_every_longmemeval_question_needs_exactly_one_verdict_per_route` | Checks that the merge names every question without an answer and every answer without a judge verdict. | a LongMemEval question silently left out of the labels, or graded by nobody, when a judge job dies. |
| `test_a_second_verdict_for_the_same_answer_stops_the_merge` | Checks that two judge verdicts for one (question, route) stop loading, naming the pair. | a stray verdict from a partial run folder silently replacing the chosen folder's verdict. |

## [tests/test_leakage_extra.py](../../tests/test_leakage_extra.py)

leakage --extra-targets: sets besides the test sets (the chat guide's source vs LongMemEval, 2026-11-22).

| Test | What it checks | Guards against |
|---|---|---|
| `test_extra_targets_reads_task_or_text_and_skips_empty` | Checks that extra_targets reads each line's task, or its text when there is no task, and drops blank or missing ones. | blank strings or lines with neither field being added as leakage targets. |

## [tests/test_longmemeval.py](../../tests/test_longmemeval.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_sample_format` | Checks that the 10-item LongMemEval sample has exactly the expected fields, all six question types, an abstention item and clean turns. | converted items with a missing or extra field, or an abstention flag that does not match the _abs question ID. |
| `test_convert_round_trip` | Checks that convert() on the raw dataset layout gives back the stored sessions, answer and map of answer-holding turns. | convert() dropping turns or losing which turns hold the answer. |
| `test_units_and_flags` | Checks that a long turn is cut into overlapping windows that keep every 13-word run whole, and that item_flags reports only a flagged turn or question. | a 13-gram overlap being missed because it straddles two windows, or a clean item being flagged as leaked. |
| `test_split_is_seeded_and_stratified` | Checks that split() gives the same split whatever the input order, spreads each question type evenly, and puts no item in two splits. | the split changing when items are read in another order, or one question type missing from held-out. |
| `test_history_prompt_orders_sessions_by_date` | Checks that history_prompt sorts sessions by date, lists every session, and ends with the question after the current date. | sessions shown out of date order, so the model reads an old fact as the newest one. |

## [tests/test_memory_route.py](../../tests/test_memory_route.py)

Memory routes (flotilla/memory/memory_route.py): availability, GRAFT documents, cache keys, the memory block, the judge,

| Test | What it checks | Guards against |
|---|---|---|
| `test_availability_is_explicit_per_item` | Checks that Memory routes are offered only on items with sessions, and that memory on a pool item raises MemoryUnavailable. | a Memory route silently running on a question with no history instead of being marked unavailable. |
| `test_normalize_item_hides_the_answer` | Checks that normalize_item turns a LongMemEval item into a memory task with the lme_judge scorer and removes the answer, answer sessions and meta. | the gold answer or the answer-session IDs leaking into what the model or router sees. |
| `test_sessions_become_dated_chunks_in_date_order` | Checks that sessions become dated chunks in date order, and that a long session is cut into numbered parts within the size limit. | chunks out of date order, or the later parts of a long session losing their date. |
| `test_graph_key_covers_history_and_build_settings_only` | Checks that the graph key changes with the history, build settings and LLM label, but not with retrieval settings like max_facts. | a graph built by the fake LLM or from another history being reused for a real run. |
| `test_graft_config_is_a_named_preset` | Checks that GRAFT settings come from named presets with unique G IDs, the env variable overrides them, and Memory configs match their base. | a Memory route changing GRAFT's method outside a named preset, or an unknown preset name being accepted. |
| `test_memory_block_is_labelled_and_dated` | Checks that the memory block has its header, dates each fact, ends before the question, and says when no facts were recalled. | recalled facts shown without dates, or the memory block placed after the question. |
| `test_judge_prompts_follow_longmemeval` | Checks that judge prompts use LongMemEval's wording for each question type and for abstention, reject unknown types, and that yes or no replies parse. | memory answers judged with a prompt that differs from LongMemEval's, so scores cannot be compared with the paper. |
| `test_judge_answer_with_fake_qwen` | Checks that judge_answer marks Canada right and France wrong with thinking off, and makes no judge call when there is no answer. | the judge running with thinking on, or spending a call on a missing answer. |
| `test_grade_refuses_memory_items` | Checks that the label grader raises an error when given a memory item. | memory answers silently counted wrong by the label grader instead of being sent to LongMemEval's judge. |
| `test_strategy_labels_with_memory_routes` | Checks that strategy labels mark pool items unavailable on Memory routes, grade LongMemEval items from judge verdicts, and count each GRAFT build once. | the GRAFT build cost for one history being counted four times, once per Memory route. |
| `test_four_routes_share_one_graph_and_see_the_memory` | Checks that the four Memory routes share one cached graph per history, see the memory in every prompt, and log build cost apart. | each Memory route rebuilding the same graph, or build tokens being added to the answer's token count. |
| `test_smalltest_run_with_a_memory_config` | Checks that smalltest.run with a Memory config skips pool items, answers LongMemEval items with memory, and logs the GRAFT build in graft_prepare.json. | real label runs sending pool items to GRAFT or putting the answer into the router record. |
| `test_cheapest_label_uses_the_rows_own_costs` | Checks that cheapest_label picks the right route with the lowest GPU-seconds on that row, uses route order on ties, and gives none if all fail. | a LongMemEval row labelled fast when memory was right and cheaper on that row. |
| `test_haiku_judge_logs_every_call_with_ids_and_cost` | Checks that the Haiku judge sends LongMemEval's prompt with thinking off and max_tokens 10, and logs each call's IDs, hash and cost. | a judge call with no usage log row, or a paid call made when there is no answer. |
| `test_merge_keeps_legacy_pool_rows_available` | Checks that merging old pool labels treats a route with a verdict as available, keeps the labels, and adds per-row GPU-seconds. | every run-03 pool row being labelled none because it lacks the available field. |
| `test_writer_v2_and_thinking_change_the_graph_key` | Checks that the writer prompt and LLM thinking change the graph build key, while user_node and log_writer_replies do not. | a G41 or G42 run reusing a G35 graph built with another writer prompt or without thinking. |
| `test_ask_for_more_adds_pool_facts_within_the_limits` | Checks that with ask_more on, a NEED MORE MEMORIES reply adds the next pool batch and asks again, up to the ask limit. | G40 on LongMemEval silently answering with only the first facts, or asking forever past the limits. |
| `test_majority_of_three_verdicts` | Checks that combine takes the majority of three verdicts per (item, route, answer), of all six when one answer sits in two folders (a tie going to the first three), keeps a missing answer wrong, and reports other counts. | one noisy Haiku verdict deciding a label (identical prompts got both yes and no), or a missing repeat passing silently. |
| `test_judge_repeats_write_one_row_per_repeat` | Checks that judge with --repeats 2 judges every answer twice, tags rows with repeat 0 and 1, and a rerun skips rows already written. | a resumed repeat job paying twice for the same verdict, or repeats that cannot be told apart. |
| `test_hand_override_changes_only_the_named_answer` | Checks that a hand override sets the verdict only for the exact answer text it names, keeps the judge's verdict as judge_correct with the evidence, and that an override matching nothing is reported. | an override silently widening to other answers, or a stale override passing unnoticed. |
| `test_overrides_apply_after_the_tiebreak_and_reach_unanimous_verdicts` | Checks that apply-overrides works on final verdicts (after the Sonnet tiebreak): it changes a unanimous Haiku yes that the tiebreak never saw, keeps tiebreak fields, and stops when an override matches nothing. | an override like lme-80ec1f4f_abs's bare "0" on deep_tools (Haiku yes 3 of 3) never reaching the labels because only split groups were revisited. |
| `test_gold_in_facts_is_fact_level` | Checks that fact-level evidence needs the normalised gold inside the shown facts' text, and does not apply to preference or abstention questions. | counting a question as having its evidence shown because some unrelated fact from the right session was shown. |
| `test_sonnet_tiebreak_replaces_only_split_groups` | Checks that the tiebreak picks only groups whose verdicts split, replaces their verdict with Sonnet's (keeping the Haiku majority), and that the Sonnet judge turns thinking off with between_tools. | a tiebreak that touches unanimous groups, or a Sonnet call rejected for sending thinking disabled. |
| `test_passage_presets_and_the_passage_block_reach_qwen` | Checks that the passage presets carry their G IDs and one shared passage budget, that G49 keeps the guide, and that a retrieval with a passage block makes the Memory task show the passages instead of the facts, with the passage counts in the trace. | arms compared on different budgets, or Qwen still seeing the fact list on a passage arm. |

## [tests/test_overlap_check.py](../../tests/test_overlap_check.py)

scripts/colab/overlap_check.py: run-03's prompts, retry loop and the overlap pass rule, with a fake model call.

| Test | What it checks | Guards against |
|---|---|---|
| `test_system_prompts_are_run03s` | Checks that the overlap check's system prompt per task type is run-03's text, character for character. | a prompt edit or a wording swap that makes API answers incomparable with run-03's labels. |
| `test_routes_match_run03_configs` | Checks that the Fast and Deep settings (one greedy sample, 32,768 cap, no tools, thinking) match run-03's configs. | an API run with a different cap, sampling or thinking switch than the labels it is compared to. |
| `test_accepted_answer_makes_one_call` | Checks that an answer the verifier accepts takes one call with the system prompt and the bare question. | extra calls or a changed user turn on the API run. |
| `test_reject_gets_one_retry_with_the_previous_turn` | Checks that a rejected answer gets one retry with the previous turn and verifier.v2's message, and the retry's answer stands. | a retry loop that differs from run-03 (no retry, two retries, or the first answer kept). |
| `test_pass_rule_within_spread` | Checks that gaps inside the per-source spread (instructions -4, AIME +3) pass. | a pass rule stricter than the measured run-to-run spread. |
| `test_pass_rule_fails_outside_spread` | Checks that a GSM8K gap of 2 (allowed 1) fails the route. | a pass rule that lets a real accuracy drop through. |
| `test_pass_rule_catches_capped_thinking_and_thinking_left_on` | Checks that Deep at half run-03's tokens and Fast with reasoning tokens both fail. | a provider that caps Deep's thinking or ignores the thinking-off switch. |
| `test_forced_config_is_the_pilots_config_with_only_the_server_moved` | Checks that each forced route keeps its config file's settings and only the server moves (thinking to reasoning.enabled). | an API forced route that differs from the pilot in anything but the provider. |
| `test_forced_code_first_call_names_python_exec_and_runs_it` | Checks that forced_code's first call names python_exec (thinking on, temperature 0, 32,768 cap) and flotilla runs it. | a forced route whose tool is optional, not executed, or run elsewhere. |
| `test_self_check_runs_the_check_program_and_stops_on_pass` | Checks that self_check makes a check call forced to python_exec, runs it here and stops on CHECK PASS. | a self-check that is skipped, unforced or judged by the model. |
| `test_pilot_cost_estimate_from_token_counts` | Checks the cost line: tokens in and out at Wafer's per-million prices. | a cost estimate off by the million or with input and output prices swapped. |
| `test_run_forced_retries_429_with_backoff_then_writes_the_question` | Checks that a 429 is retried after 3 s, then 6 s, and the question is then answered, written and printed. | a rate limit that kills the run, or retries without the backoff the user set. |
| `test_run_forced_stops_on_any_other_error_and_saves_nothing` | Checks that a non-429 error raises CallFailed, sends no further call (no verifier retry) and writes nothing. | a failed call saved as an empty answer, or a run that keeps spending after a failure. |
| `test_run_forced_resumes_and_stops_at_max_cost` | Checks that ids already in out are skipped on a rerun, and that max_cost stops before the next question. | paying twice for finished questions, or a cost cap that is ignored. |
| `test_pool_rows_checks_the_pool_against_the_pilot` | Checks that the pool must hold 1,450 unique ids, no GPQA, and every pilot question unchanged, and 'task' becomes 'question'. | labelling a pool whose pilot questions or gold differ from the ones gate 0 checked. |
| `test_check_first_flags_a_forced_code_answer_without_a_tool_round` | Checks that the first answer is flagged when forced_code made no tool round, the provider is not Wafer or the cost is unbilled. | starting the full run after a first answer that did not go through the tool loop on Wafer. |
| `test_pilot_agreement_counts_kappa_token_ratio_and_tool_calls` | Checks agreement, Cohen's kappa, the median API/GPU token ratio with its interval, the tool-call ratio and the n<15 flag. | an agreement table that compares the wrong columns or hides small task types. |
| `test_run_pool_runs_the_pilot_first_for_every_route_and_caps_the_total` | Checks the order (pilot questions for all routes, then the rest) and that max_cost caps the total over all routes. | spending on the remaining pool before the pilot comparison, or a cap applied per route only. |
| `test_run_forced_fixed_skips_failed_questions_and_ignores_error_none` | Checks the fixed runner: ERROR None is not a failure, a question failing all 4 tries goes to the _failed file, and 5 failures in a row stop the run. | self_check's empty check step counted as a failed call, or one bad question killing the whole run. |
| `test_rerun_ids_backs_up_removes_reruns_and_reports` | Checks rerun_ids: a timestamped backup, only the given ids of that route removed and rerun, before/after accuracy printed, max_cost capping the rerun only. | losing the old answers, rerunning or deleting the wrong records, or a cap counted against the file's earlier spend. |
| `test_forced_rules_mc_question_reaches_constraint_check_without_constrained_response` | Checks a science_mc question through the real forced_rules route (fake model listing constrained_response): constraint_check runs with no rule, the model sees no constrained_response, the drop is logged and stamped. | a rules path that skips the multiple-choice drop, as in the 2026-12-11 rerun (mmlupro-10662 checked "I" three times). |
| `test_runner_refuses_stale_code` | Checks that stale_modules finds a loaded flotilla module whose file changed after import, that the runner and rerun_ids then stop before writing or backing up anything, and that a notebook patch does not count. | a git pull in a running Colab kernel leaving the old rules step in memory while the run looks up to date. |
| `test_build_cost_labels_one_row_per_question_with_gpu_and_tabpfn_costs` | Checks build_cost_labels on a fake pool: gpu_wall routes keep run-03's wall seconds and verdicts, forced routes get the fake TabPFN's smeared prediction (the pilot's mean seconds) from 19 features, API verdicts, forced_rules science_mc flagged, a missing API record left empty, parquet saved, oracles printed. | a cost table mixing up routes or units, training on the wrong route's pilot times, or dropping the uncertainty flag. |
| `test_route_set_config_is_the_decision_and_oracle_cost_takes_the_cheapest_right_route` | Checks that configs/route_sets/router_7.json holds the 7 decided routes (fast, tools, deep, vote, forced_code, forced_rules, self_check) and its 3 drops, and that oracle_cost takes the cheapest right route per question. | the router choosing from a route list that drifts from the decision record, or an oracle cost that counts wrong or missing routes. |
| `test_router_data_returns_the_race_split_and_cached_embeddings` | Checks router_data: ids, texts, table, task types, train ids = train split minus test300, test300 as the race draws it, and the embeddings race_routers cached (None when not cached). | a hand-trained router using a different split or test set than the race it is compared with. |
| `test_eval_router_scores_like_the_race` | Checks eval_router: accuracy, mean cost and pick share of the given picks (list or dict), always_vote, always_deep and the oracle on the same questions, an unknown route refused, a pick with no verdict counted wrong and listed. | hand-trained routers scored differently from race_routers' numbers. |
| `test_chain_env_joins_runs_signals_and_agreement` | Checks chain_env: one row per (id, route) with router_train_7's correct and cost_s, normalized answers, regular-route signals from the traces and forced-route signals from the API records (verifier attempts, self_check flags), every route pair's agreement (sympy for math, None without a saved run), and router_data's split. | an offline chain policy trained on verdicts, costs or splits that differ from the router's, or on answers compared as raw strings. |
| `test_eval_chain_scores_stop_or_escalate_like_eval_router` | Checks eval_chain: the final route's verdict, step 1 cost plus the escalation's, escalation rate, the same baselines as eval_router, and refusals (unknown route, escalating to the step-1 route). | chain results scored on another scale than the router race, or a chain that 'escalates' to the run it already has. |
| `test_norm_answer_makes_answers_comparable_across_routes` | Checks norm_answer: math option letters become the option's value, LaTeX and plain forms meet, science_mc keeps the letter, code drops fences and blank lines, empty answers are None. | agreement signals that call equal answers different because of formatting. |
| `test_regrade_router_train_swaps_regular_verdicts_and_keeps_costs` | Checks regrade_router_train: the gpu_wall routes take grader 2's verdicts, costs and forced routes stay, the old table is backed up, and a table whose wall seconds differ from the costs is refused. | regular routes graded by grader 1 next to forced routes graded by grader 2, or a rebuild that silently changes costs. |

## [tests/test_references.py](../../tests/test_references.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_every_named_source_is_in_references` | Checks that every key in a file's Sources line (prompts, package code, scripts, tests) is listed in docs/reference/REFERENCES.md. | a file crediting a source that the references page does not cite, link or licence. |
| `test_every_prompt_file_names_its_source` | Checks that every prompt file in prompts/ (legacy ones aside) has a Sources line near its top, original or borrowed. | a new prompt copied from a paper without saying so. |
| `test_reference_entries_point_at_real_files` | Checks that every repository path named in REFERENCES.md exists, and that the main borrowed-code files carry a Sources line. | a references page that credits files which were renamed or deleted. |

## [tests/test_rl.py](../../tests/test_rl.py)

flotilla/rl: the training stream builder, the chain policy, the learner loop (dry run on a fake env), the metrics

| Test | What it checks | Guards against |
|---|---|---|
| `test_dedupe_drops_exact_and_near_copies_of_benchmarks_and_itself` | Checks the MinHash dedupe: an exact copy (case and punctuation changed) and a near copy (one word changed in a long question) of a benchmark question are dropped and attributed to their set, a repeat within the candidates is dropped, an unrelated question is kept. | benchmark questions leaking into the live RL stream through reformatting. |
| `test_source_rows_are_in_the_pool_format_and_grade_with_the_pool_graders` | Checks the source adapters: APPS stdin tests converted and call-based problems skipped, ARC and SciQ as lettered multiple choice with the right gold letter, RLVR-IFeval with its ground truth, math with its answer; each graded right and wrong by overlap_check.grade. | stream questions the pool's graders cannot grade, or grade wrongly. |
| `test_build_mix_is_shuffled_across_types_and_refuses_gpqa` | Checks build: per-source dedupe report, the requested count per task type, a stream position on every row, types interleaved, and a GPQA row refused. | a stream ordered by type (stages would see one type at a time) or GPQA text in the stream. |
| `test_pool_overlap_counts_copies_by_source_without_changing_the_pool` | Checks pool_overlap: pool questions copying a target set are counted by source (multiple choice matched on the stem too), others not. | an overlap report that misses MMLU-Pro copies because the pool appends the options to the stem. |
| `test_policy_thompson_picks_learn_from_data_and_escalate_on_low_confidence` | Checks the ensemble policy: with data where only vote is right, the greedy pick is vote; Thompson draws differ only through the bootstrap copies; the stage-2 threshold escalates when P(right) is below it; signals become 12 numbers. | a learner that ignores its observations or escalates regardless of the flip model. |
| `test_dry_run_goes_through_the_stages_and_writes_metrics_checkpoints_and_decisions` | Checks the learner on a fake saved-run env: offline start, every window's metrics row with the monitor's field names, a checkpoint per window that restores, stage moves logged with a reason, and the final decision recorded. | a live run whose loop, metrics names or checkpoints break only once the GPU is paid for. |
| `test_pause_hook_is_called_and_the_learner_waits_for_the_decision_file` | Checks a decision point: the learner checkpoints, writes pending_decision.json, calls the pause hook, reads decision.json and applies it (next stage), and the budget limit pauses too. | a live run that keeps spending while waiting for the user, or loses its place when the instance is stopped. |
| `test_metrics_server_serves_rows_and_the_monitor_page_in_its_style` | Checks GET /metrics.json (a list of window rows, CORS open) and the monitor page on its own port, and the page's style: the given colors, fonts and 30 s refresh, no blue and no dark background. | the deploy monitor reading other field names, or a page off the requested style. |
| `test_stage_gate_is_paired_with_deep_from_stage_3_and_uses_the_reference_slice_in_stages_1_and_2` | Checks beats_deep: from stage 3 the chain is compared with deep's own step-1 answers on the same questions (95% CI of the paired accuracy difference above 0, positive reward difference); a tie or a noisy gain does not pass; stages 1 and 2 use the pooled reference slice; since 2026-12-13 every stage uses it and the router picks step 1 everywhere (the paired gate is kept for a deep-first stage set in DEEP_FIRST). | moving stages on the noise of a small always-deep sample, as the first dry run did. |
| `test_dry_run_reports_each_pass_and_marks_seen_questions` | Checks the dry run's passes: every window row carries its pass and seen_questions, passes.json summarizes each pass separately, and passes 2+ are marked as seen questions. | replayed questions the policy has already learned from being read as live performance. |
| `test_chain_outcomes_are_logged_per_question_and_counted_per_window` | Checks the stage 2-4 chain log: each question's step-1 and step-2 routes and verdicts and its outcome (fixed, broke, wasted, both_wrong, missed, kept) in chains.jsonl, the per-window counts in metrics.jsonl, and the monitor's fixed and broke chart. | escalations that look fine on accuracy while breaking as many answers as they fix. |
| `test_spend_ledger_charges_instance_uptime_plus_disk_and_is_what_the_budget_reads` | Checks the spend ledger: running time counted between close ticks, a stop (long gap) not charged, the disk charged for every day since creation, check's exit code at the limit, and a live Budget reporting the ledger's number rather than summed question seconds. | a budget that sums per-question seconds (overcounting batched questions, missing idle and boot time) or an auto-shutdown that disagrees with the learner. |
| `test_cost_sensitivity_reports_flags_for_predicted_costs_and_labels` | Checks the cost sensitivity run on a fake env: every route x0.8/x1.2 and all together for predicted costs, each forced route's labels x0.8/x1.2, picks and escalations changed, accuracy and cost deltas, oracle coverage and cost, and the flag rule (5% picks, 1 point, 10% cost). | launching the live run on a starting policy whose picks flip with small errors in the cost labels. |
| `test_token_cost_relabels_replay_and_live_runs_while_the_budget_still_charges_wall_seconds` | Checks the GPU-independent cost: a saved run's cost is tokens_out + W * tokens_in in the tokens unit (wall seconds in the seconds unit), the offline policy's cost heads learn tokens, a live API record's cost comes from its token counts while the budget and the spend ledger are charged its wall seconds, the window metrics and chains carry wall seconds, $, tokens and H100-equivalent seconds (always-deep too), the monitor's cost chart plots H100-equivalent seconds with tokens on a second axis, and the default lam is per token. | a reward whose lam silently changes with the GPU, or a budget or shutdown driven by tokens. |
| `test_concurrency_1_is_the_serial_learner_and_8_answers_the_same_windows` | Checks --concurrency: 1 reproduces the serial learner's dry run exactly (every window's stage, accuracy, costs, escalation and exploration as before the change); 8 in flight with per-question generators answers the same questions in every window with near-identical metrics; with the same per-question generators and no mid-window refit, 1 and 8 give identical results. | batching the live run silently changing what the learner decides, or mixing up which question a result belongs to. |
| `test_concurrent_window_overlaps_runs_records_each_once_and_retries_a_drained_question` | Checks the concurrent window with a slow env: up to N runs overlap, every run is logged once and observed once, every question of the window is answered once and in question-index order, and a question whose API answered 503 (draining) is not counted, stops new starts, and is retried first in the next window. | lost or doubled results under threads, or a draining instance's half-answered question counted as answered. |
| `test_budget_rule_stops_new_questions_mid_window_and_keeps_the_rest_queued` | Checks the dispatch rule: a question starts only while spent + (in flight + 1) x the running mean cost of a finished question stays within the limit; once it fails no new run starts, the questions in flight finish, the unstarted ones stay in the stream for later, and the learner pauses for a decision. | concurrent questions pushing spend past the budget, or a budget stop silently dropping questions. |
| `test_a_timeout_or_api_error_is_one_failed_run_with_reward_0_not_a_crash` | Checks the live learner against a stand-in API where some questions time out and one answers 500: the window finishes, each such run is logged once as failed (wrong, reward 0, cost 0 in tokens, its error kept, wall seconds charged), the heads never observe it, and every other question is answered and observed as usual. | one slow answer killing the whole live run and losing the window (the 2026-12-12 L4 crash). |
| `test_mid_window_checkpoint_every_25_answers_and_resume_reruns_only_unfinished_questions` | Checks --checkpoint-every: a window of 60 with up to 4 in flight checkpoints after every 25 finished answers; the process dies at the 56th run; a fresh learner restored from the latest checkpoint resumes inside the same window, keeps the 50 finished answers, runs only the other 10 (those in flight at the crash included) and finishes the window with all 60 answered once, then moves on. | a crash or reboot losing up to a whole window of paid GPU time, or a resume answering questions twice. |
| `test_auto_rules_answer_the_learners_pauses_and_log_each_decision_with_its_reason` | Checks --auto-decide rules for the unattended live run: the budget limit stops, a stage that kept losing accuracy moves to the next stage (stage 4 repeats), the end of stage 4 repeats it, anything else repeats; each is logged to decisions.jsonl with its rule and reason, and the pause hook is never called. | an unattended run hanging on a decision nobody answers, or stopping on anything but the budget. |
| `test_code_rows_keep_their_tests_in_the_stream_file_and_a_row_without_them_is_graded_by_id_or_public_tests` | Checks the stream file keeps every column any row has (code rows keep tests and difficulty after a math row), and a code row without tests is graded by the stream's tests for its id, then its public tests, else fails as one failed run. | every code run of the live stream failing with KeyError: 'tests', so code is never learned. |
| `test_invalid_runs_leave_every_window_stat_and_the_reference_and_old_ones_are_invalidated_after_the_fact` | Checks a grading error (GradeError: a code row with no tests) is logged invalid and left out of the window's accuracy, costs, picks and the always-deep reference; and invalidate, run on two stage-1 windows where code runs failed with a bare KeyError: 'tests', marks them invalid in runs.jsonl, drops them from the reference and recomputes each window's accuracy, reward, costs and reference from what is left (checked against runs.jsonl), leaving the heads' data unchanged. | ungradable runs counting as wrong answers in the stage gate and the reported numbers. |
| `test_the_stall_watchdog_dumps_every_threads_stack_and_exits_1_when_the_learner_stops_making_progress` | Checks --stall-s: with the main thread stuck (a refit that never returns), the learner prints every thread's stack and exits 1 within seconds, so systemd restarts it from its checkpoint; a learner that keeps finishing questions, then idles after its run, is never killed. | the learner hanging for 16 hours with the GPU idle and nothing in the logs (2026-12-13). |
| `test_live_weighting_calibration_stratified_reference_and_recalibrate` | Checks the 2026-12-13 corrections: offline rows share a total weight that follows the live count (floor, full, shrinking to a quarter at 300 live rows); calibration learns stacked logit offsets from live rows so an overconfident route on a harder live task type is pulled down to its live accuracy; the reference slice keeps the window's task mix; stage 2's step 1 is the router's; recalibrate tags an old checkpoint's live rows, undoes a fresh move to stage 2 and restarts stage 1's gate for 3 windows. | the stage-1 failure of the first live windows (heads fit almost only on the easier offline pool, deep predicted 90% right on live math where it got 62%). |

## [tests/test_rl_router.py](../../tests/test_rl_router.py)

flotilla/routers/rl_router.py with fake models only: masks, stop, the supervised start, reward with the time penalty, chain

| Test | What it checks | Guards against |
|---|---|---|
| `test_masks_memory_repeats_stop_and_budgets` | Checks that the policy mask hides Memory on pool questions, limits repeats, allows stop only after a step, and enforces GPU and step budgets. | the RL policy running the same greedy route twice or going past max_gpu_s on one question. |
| `test_untrained_policy_starts_from_the_supervised_pick_and_stops_on_accept` | Checks that an untrained policy takes the supervised pick first, stops after an accept, and moves to the best route after a reject. | a new policy ignoring the supervised pick, or stopping on an answer the verifier rejected. |
| `test_update_moves_q_towards_targets_and_save_load` | Checks that repeated updates pull the Q-value toward the target, and that a saved policy loads with the same Q-values and update count. | a resumed run starting from a policy whose weights or update count were lost on save. |
| `test_gpu_clock_shares_time_between_steps` | Checks that GpuClock splits GPU time equally between steps running at the same time and counts time with no step as idle. | two parallel steps each being charged the full wall time. |
| `test_every_route_reaches_the_model_with_its_own_settings` | Checks that each route runs through the real loop with its own sample count, and the GRAFT build is charged only on the step that asks. | vote running one sample instead of five, or the graph build being charged on every Memory route step. |
| `test_chain_reward_time_penalty_targets_and_log` | Checks that a chain moves to vote after a rejected fast step and logs steps, GPU-seconds, the reward with the alpha time penalty, and the Q targets. | a wrong final answer earning anything other than minus the time penalty. |
| `test_final_rules` | Checks that final_answer returns the last accepted answer, the last answer, or the vote winner as each rule says, and None when there are no steps. | a chain under the last_accept rule returning a rejected answer when an earlier step was accepted. |
| `test_train_resume_and_config_guard` | Checks that training resumes after a job killed mid-write without redoing finished epochs, refuses a changed alpha or held-out IDs, and logs compute. | a resumed run repeating epoch 0 or continuing with a different alpha than the run it extends. |
| `test_held_out_never_read_without_the_flag` | Checks that the held-out split is refused without the flag, its lines are never parsed, and a held-out item cannot be run as a chain. | the RL router reading or training on held-out questions. |
| `test_exclusions_from_the_audit` | Checks that exclusions list only the audit's wrong-gold questions, round-trip through a file, and stop when the two audit files disagree. | a model-wrong question excluded as wrong gold, which would change the beyond-oracle count. |
| `test_beyond_oracle_counts_only_questions_every_route_missed_minus_wrong_gold` | Checks that beyond_oracle counts only solved questions that every fixed route missed, and leaves out those with a wrong gold. | a solved wrong-gold question being reported as beating the oracle. |
| `test_evaluate_on_dev_reports_beyond_oracle_with_chains` | Checks that evaluate on dev writes chains, a table and a beyond-oracle report when a second vote run solves questions every fixed route missed. | the beyond-oracle table counting a wrong-gold question, or losing the repeat number of a sampled step. |
| `test_dry_run_end_to_end` | Checks that the dry-run command writes a table marked DRY RUN, the wrong-gold exclusions, and six train and six eval chains. | dry-run output that could be mistaken for a real result. |
| `test_estimate_from_labels` | Checks that the estimate command counts train questions per epoch, gives positive GPU-hours, and simulates the dev questions. | a compute estimate that leaves out the dev questions or reports zero GPU-hours. |
| `test_offline_train_and_evaluate_replay_stored_routes_without_a_model` | Checks that offline-train and offline-evaluate replay stored routes once each, with full answers, and build no client. | an offline run that calls a model, or uses answers that disagree with the labels. |

## [tests/test_route_picker.py](../../tests/test_route_picker.py)

flotilla/routers/route_picker.py: the supervised route picker v1 on a tiny fake cost table, with a fake embedder.

| Test | What it checks | Guards against |
|---|---|---|
| `test_pick_scores_p_minus_lam_cost_and_respects_availability` | Checks pick_routes: argmax of P(correct) - lam * cost, ties to the cheaper route, only available routes when given. | a picker that ignores cost at lam > 0 or picks a route with no verdict on that question. |
| `test_race_trains_on_train_minus_test_and_reports_everything` | Checks race on the fake table: question text only, train split minus test ids, three models (TabPFN faked) scored on test ids per lam, a chosen model by out-of-fold utility, calibration, leave-one-dataset-out for the four sources, cost sensitivity flags and baselines. | test questions in training, a model chosen on test300, or a missing part of the report. |
| `test_tabpfn_is_skipped_without_its_token` | Checks that the TabPFN model is skipped with a message when TABPFN_TOKEN is not set, and the race goes on. | a Colab run that dies on a missing secret after the other models trained. |
| `test_heads_add_drop_and_save_load_pick_the_same` | Checks that dropping and adding one route's head leaves the other heads and the encoder alone, and that save_router / load_router give the same picks and the route config. | a new route needing a full retrain, or a saved router the service cannot load or that routes differently. |
| `test_gpqa_rows_are_refused` | Checks that a table with a GPQA row (by id or source) is refused before any training. | GPQA questions reaching the router's training data. |
| `test_test300_ids_reproduce_the_cost_notebook_draw` | Checks test300_ids: rows with deep tokens and seconds > 0, pilot questions excluded, 300 drawn with default_rng(20261205) in router-table order. | a different test set than the cost models used, or pilot questions in it. |

## [tests/test_session_docs.py](../../tests/test_session_docs.py)

The session documents (docs/session/) must match scripts/SHA256SUMS, which scripts/sync_session_docs.py

| Test | What it checks | Guards against |
|---|---|---|
| `test_session_docs_match_their_manifest` | Checks that the files in docs/session/ are exactly those listed in scripts/SHA256SUMS and that each file's hash matches. | a session document edited in one repo without running scripts/sync_session_docs.py. |
| `test_status_open_experiments_table` | Checks that the Open experiments table in STATUS.md has the fixed columns, rows numbered 1 to n, one of six states, and a date on every row. | a deleted row or an unknown state in the experiments table. |

## [tests/test_strategy_router.py](../../tests/test_strategy_router.py)

flotilla/routers/strategy_router.py on small synthetic labels: route order and masks from the labels, "none" items, ties,

| Test | What it checks | Guards against |
|---|---|---|
| `test_load_routes_masks_costs_and_held_out_untouched` | Checks that load orders routes cheapest first, masks memory on items without one, scales costs by wall time, and refuses held-out. | the router being trained with a memory route on items that have no history. |
| `test_label_index_cheapest_correct_and_none` | Checks that label_index gives the cheapest correct available route, or -1 when no route is right. | a label pointing at a route that was right but not available on that item. |
| `test_argmax_and_threshold_rules_respect_masks_and_ties` | Checks that masked_argmax and cheapest_above skip masked routes, prefer the cheaper route on ties, and fall back to the top score. | a router picking memory on an item without a history because its score was highest. |
| `test_evaluate_refuses_unavailable_and_counts` | Checks that evaluate raises on a pick of an unavailable route and reports accuracy, pick counts, per-source results and output tokens. | an evaluation that silently scores memory picks on items with no memory. |
| `test_best_fixed_oracle_keep_rule_and_choice` | Checks the best fixed route choice, the oracle picks, the keep rule's thresholds, and picking tau by the keep rule or by accuracy. | memory being chosen as the best fixed route although it is not available on every item. |
| `test_lr_and_knn_never_pick_masked_routes` | Checks that the logistic regression and kNN routers never pick a masked route at any tau, and pick memory where it exists and deep elsewhere. | a trained router sending items without a history to the memory route. |
| `test_knn_none_neighbour_and_missing_route_prior` | Checks that a kNN neighbour no route solved gives zero for every route, and that a route the neighbour lacks falls back to its training accuracy. | a route missing on the neighbour being scored as if the neighbour had answered with it. |
| `test_train_and_evaluate_cheap_routers_end_to_end` | Checks that training bge_lr and kNN with fake embeddings writes their meta files and a dev table with fixed and oracle rows, and no held-out table. | a held-out table being written by a train run, or a fixed memory row when memory is not on every item. |
| `test_per_item_costs_pick_the_cheaper_route_on_each_row` | Checks that label_index, cheapest_above and masked_argmax use per-row GPU costs when given, and the global route order on ties or without them. | a LongMemEval row labelled fast at 300 GPU-seconds when memory was right at 40. |
| `test_load_reads_row_costs_and_task_text` | Checks that load reads per-row gpu_seconds and a row's own task text, and that labels and oracle picks use those row costs. | per-row costs in merged labels being ignored in favour of the job-wide average. |
| `test_item_text_longmemeval_reads_the_question` | Checks that item_text gives a LongMemEval item's history mark and question without the session text, and a pool item's task unchanged. | the router embedding the whole chat history, or the word memory, instead of the question. |
| `test_train_subset_nested_stratified_and_seeded` | Checks that train_subset keeps source proportions, nests smaller fractions inside larger ones, keeps ID order, and changes only with the seed. | learning-curve subsets that are not nested, so a bigger subset drops questions a smaller one had. |
| `test_lr_router_pickles_when_run_with_dash_m` | Checks that LRRouter can be pickled when strategy_router runs as python -m. | saving the trained router failing because its class was defined under __main__. |

## [tests/test_supersede_check.py](../../tests/test_supersede_check.py)

flotilla.memory.supersede_check on hand-made graphs (the real-model check runs on the cluster; see the module docstring).

| Test | What it checks | Guards against |
|---|---|---|
| `test_all_steps_pass_when_the_newer_fact_wins` | Checks that check() passes extract, link and retrieve when both facts exist, the newer one supersedes the older, and the older is marked outdated. | a correct graph and retrieval being reported as a failed supersede. |
| `test_each_failing_step_is_reported` | Checks that check() fails the link and retrieve steps when a reworded new fact has no SUPERSEDES edge, and fails extract when the old fact is missing. | a broken step hidden behind a pass, so the wrong part of GRAFT gets blamed or fixed. |
| `test_chain_and_anchor` | Checks that check() follows a chain of SUPERSEDES edges, uses the anchor word to ignore unrelated facts with the same number, and reads 50th as 50. | a fact like 10 pages a night being taken as the old episode 10 fact. |
| `test_toy_items_carry_their_check` | Checks that the four toy items carry old, new and anchor values, dated sessions in order, the new value as answer and the old in session 1. | toy items whose answer or session order does not match their supersede check. |

## [tests/test_system.py](../../tests/test_system.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_parse_final_takes_last_json_block` | Checks that parse_final takes the answer and confidence from the last JSON block, and gives None when there is no JSON. | an early draft answer in the reasoning being taken as the final answer. |
| `test_vote_math_groups_equivalent_answers` | Checks that the maths vote counts 1/2, 0.5 and the LaTeX fraction for one half as the same answer. | equal maths answers written in different forms splitting the vote. |
| `test_vote_letters_and_code` | Checks that the letter vote ignores case and that the code vote picks the program that passes the public tests. | b and B being counted as different answers, or a failing program winning the code vote. |
| `test_verifier_deterministic_checks` | Checks that the verifier accepts a parseable maths answer and rejects a missing answer, an out-of-range letter, and an answer breaking a lowercase rule. | a verifier that accepts option E when the question only has A to D. |
| `test_retry_message_says_wrong_and_gives_reason` | Checks that the retry message says the answer was wrong, repeats it, and gives the verifier's reason, or says no answer could be parsed. | a retry that does not tell the model why its answer was rejected. |
| `test_solver_messages_include_task_type_addition` | Checks that the maths solver system prompt includes the sympy addition and that the user message is the task. | maths questions sent without the instruction to use sympy. |
| `test_valid_option_counts_options_in_the_question` | Checks that n_options counts the lettered lines in the question up to J, uses the options list when given, and falls back to four. | a verifier that accepts option K when the question only has A to J. |
| `test_llm_check_prompt_comes_from_verifier_v2` | Checks that the LLM check messages come from verifier.v2 and that parse_llm_verdict reads the verdict and reason, or gives None without JSON. | the checker using a different prompt than verifier.v2, or a reply without JSON read as a verdict. |
| `test_llm_check_reject_drives_one_retry` | Checks that an LLM check reject, run with thinking off at temperature 0, leads to one retry whose answer is kept and counted in compute. | the checker's model call being left out of the compute count, or the rejected first answer kept as final. |
| `test_llm_check_off_or_exact_check_present_means_no_checker_call` | Checks that no LLM check call is made when llm_verify is off, or when the task type already has an exact check, as maths does. | paying for an LLM check on maths answers that the exact check already verifies. |
| `test_llm_check_unparseable_reply_accepts` | Checks that an LLM check reply with no readable verdict accepts the answer without a retry. | a garbled checker reply forcing a retry of an answer that was fine. |
| `test_constraint_check_on_memory_reads_only_the_question` | Checks that constraint_check on a LongMemEval history or a GRAFT memory block finds no constraints from old sessions, while an instruction task keeps its own. | "add a P.S." or "at least 500 words" from an old chat session failing a memory answer (run-04 Vote+Tools). |
| `test_usc_tie_rule_picks_the_named_response` | Checks that with tie_rule usc and five different free-text answers, one Qwen call (thinking off, temperature 0, question only) picks the named response, and that an unparseable reply keeps the first answer. | the free-text vote taking sample 0 when no two answers match (9 run-04 Vote+Tools losses), or the tie call seeing the whole chat history. |
| `test_usc_tie_rule_only_on_free_text_ties` | Checks that the USC call is skipped when two answers match, when tie_rule is first, and on maths votes. | paying for a tie call when the vote already has a majority. |

## [tests/test_tests_doc.py](../../tests/test_tests_doc.py)

docs/reference/TESTS.md lists every test, generated from the docstrings (scripts/make_tests_doc.py).

| Test | What it checks | Guards against |
|---|---|---|
| `test_tests_doc_lists_every_test_and_is_up_to_date` | Checks that every test has a two-line docstring and that TESTS.md matches what the docstrings generate. | a new or changed test that TESTS.md does not describe, so the plain-words list drifts from the code. |

## [tests/test_tools.py](../../tests/test_tools.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_sympy_check_equivalent_forms` | Checks that sympy_check treats one half and 0.5, and a boxed 2 times root 2 and root 8, as equal, and 3 and 4 as different. | a right maths answer marked wrong because it is written in another form. |
| `test_python_exec_and_public_tests` | Checks that python_exec runs code on stdin, stops an endless loop with a timeout, and that run_public_tests reports 2/2 passes. | an endless loop in generated code hanging the run. |
| `test_constraint_check_detects_and_checks` | Checks that constraint_check finds the lowercase, word count and no-comma rules, passes an answer meeting them, and fails one breaking all. | an instruction answer passing while it breaks the task's lowercase, length or comma rules. |
| `test_constraint_check_json_and_ending` | Checks that a JSON answer missing the required ending phrase fails, and that JSON inside a code fence passes the JSON rule. | a JSON answer in a code fence being rejected as not JSON. |
| `test_forbidden_keywords_are_not_required` | Checks that keywords the task forbids fail the answer when present and are not required when absent. | a correct answer rejected for not containing words it was told to leave out. |
| `test_postscript_uses_the_asked_phrase_after_the_main_text` | Checks that the postscript rule looks for the phrase the task asks for, such as Addendum or PS, after some main text. | a postscript starting with Addendum being rejected, or a postscript with no main text before it being accepted. |
| `test_markdown_divider_paragraphs` | Checks that paragraphs split by the markdown divider * * * are counted against the asked number. | a two-paragraph answer with a * * * divider being counted as one paragraph. |
| `test_capital_word_limit_is_a_count` | Checks that the all-capitals word limit counts capitalised words against the asked maximum. | an answer with one capitalised word rejected under an at most 2 times limit. |
| `test_whole_output_json_is_met_by_the_loop` | Checks that the whole-output JSON rule passes only when the loop wraps the answer, and that a JSON array request does not block bullets. | a correct answer rejected as not JSON when the Flotilla loop already wraps its output in JSON. |
| `test_float_outputs_within_tolerance` | Checks that same_tokens matches floats that differ only in the last digits and still tells apart different numbers and integers. | a correct code output failing a test over float rounding in the 15th digit. |
| `test_math_format_matches` | Checks that the maths grader accepts answers equal to the gold without dollar signs or LaTeX text, and the right letter in a lettered question. | answering C, where option C is 0.20, being graded wrong against a gold of 0.20. |
| `test_math_unicode_units_and_thousands` | Checks that the maths grader accepts Unicode infinity, union and root signs, thousands separators, and a unit or short phrase around the number. | 852 BC graded wrong against a gold of 852, or 650 graded right against 670. |

## [tests/test_toy_gate.py](../../tests/test_toy_gate.py)

| Test | What it checks | Guards against |
|---|---|---|
| `test_toy_gate_stops_on_missing_answer_or_unforced_first_call` | Checks that the toy gate flags an empty final answer, a forced route whose first call did not name its tool or called another tool, an unparsed rule list, and a self-check with no program. | the pilot starting after a route quietly failed to parse, skipped its forced tool or never ran its check. |
| `test_toy_gate_grades_known_answers` | Checks the toy grader: a number inside a sentence, a fraction, a letter and a lowercase answer containing the city. | right toy answers reported wrong because of formatting. |

## Gaps

Things nothing tests yet (written by hand; the generator keeps this section).

- **Every LongMemEval question has exactly one judge verdict per route.** The label merge now stops and names every
  question with no answer, every answer with no verdict, and every pair with two verdicts
  (`flotilla/routers/strategy_labels.py`, tested in `tests/test_label_merge.py` on toy data). No test reads the real label
  files: run-04-lme was checked once by hand on 2026-11-22 (5,000 verdicts, 500 questions x 10 routes, none missing,
  none twice).
- **The LLM check (F33, F34) on a real server.** Its tests use a fake model client; the first real use is test 06.
- **The truncation rule for histories past the window** (protocol section 11). Not built yet, so not tested; it needs a
  test before any run past the window.
- **Supersede on chat histories with a real model.** The checker is tested on hand-made graphs
  (`tests/test_supersede_check.py`); whether Qwen's writer and GRAFT get it right is a cluster check (status row 23).
- **Scorer names.** The format tests check each item's scorer against a fixed list, not against `scoring.SCORERS`
  (importing it needs math_verify, which the Mac lacks).
- **RULER generation.** The format test uses exported items; a change in how lm-eval builds RULER would only show in
  `export_ruler.py`'s own count checks at build time.
- **IDs across documents.** Nothing checks that every system config, status row or test table names a candidate that
  exists in the registry.
