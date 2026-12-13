# Graph Report - razorfish  (2026-12-13)

## Corpus Check
- 244 files · ~214,107 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 6, .service 1, .timer 1)

## Summary
- 3059 nodes · 7644 edges · 159 communities (127 shown, 32 thin omitted)
- Extraction: 86% EXTRACTED · 14% INFERRED · 0% AMBIGUOUS · INFERRED: 1034 edges (avg confidence: 0.9)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `0a3ebb36`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Config
- pokerbench.py
- workflow.py
- standard_bots
- scanner.test.js
- random
- test_cotrain.py
- mirror.test.js
- multiway_cfr/game.py
- blackrain.py
- NodeTable
- exploitability.py
- test_merge.py
- merge.py
- Analyzer
- vpip.test.js
- time
- ref_node_test
- export.py
- trained.js
- holdem_cfr/compare.py
- stats.py
- bot-vs-rules.js
- LooseAggressive
- checkpoint.py
- train.py
- analyzer.js
- json
- ev-prior.js
- OpponentProfiler
- GitHubError
- branch.py
- test_rulesets.py
- session-review/cli.js
- mirror-advisor/cli.js
- slumbot.py
- evaluate
- recorder.js
- games/abstraction.py
- names.test.js
- steps
- RulesBot
- test_stats.py
- make_scan_templates.py
- core.js
- EVPrior
- profiler.test.js
- runs.py
- pytest
- audit.py
- test_dashboard_page.py
- ref_node_assert
- train_parallel.py
- table_eval.py
- test_table.py
- review.js
- Deal
- steps
- monitor.py
- test_blackrain.py
- advisor-tests
- Release
- sync_blueprint.py
- best_response_value
- observations.test.js
- value-leak.js
- test_static_dashboard.py
- run_card
- playstats.py
- amounts.js
- scanner.js
- core.test.js
- Attacker
- random
- hud.js
- render.js
- ocr.js
- sys
- NLHEState
- math
- translate_size
- ._traverse
- ledger.py
- subprocess
- dashboard.yml
- .infoset
- test_audit.py
- test_runs.py
- test_champion.py
- Training together on two computers
- Project handoff
- Co-training: two computers, one bot
- merge
- LeducState
- headline
- strength_index.py
- Config
- Mirror advisor
- bot_table
- session-review.test.js
- static_page
- State
- test_branch.py
- AGENTS.md
- Handoff
- settle
- warm_start.py
- scripts
- Session review
- Live opponent profiling (mirror advisor)
- make_amount_fixtures.py
- Compact infoset storage
- strength
- publish_dashboard.sh
- coder.md
- planner.md
- reviewer.md
- tester.md
- holdem-cfr
- Luck-adjusted scores and the league field
- html
- multiway-cfr
- score_card
- Clock
- _ListMCCFR
- start.sh
- rules-worker.js
- holdem-cfr
- Value extraction: does the bot bet its strong hands? (2026-12-10)
- poker-advisor
- Dashboard publisher (Oracle VM `poker-train`)
- Hybrid bot: trained blueprint with the rules + EV model as a safety net (2026-12-10)
- test_history_survives_a_failed_upload
- poker-advisor
- benchmark_slumbot.sh
- kuhn-cfr/AGENTS.md
- kuhn-cfr/README.md
- run_training.sh
- cotrain/AGENTS.md
- replace-rules-ev.md
- render
- gzip
- install.sh
- holdem-cfr
- kuhn-cfr
- multiway-cfr
- seats.js
- NodeView
- test_exploit_unit.py
- test_botstats.py
- test_strategy_not_scored_until_it_matches_the_latest_base

## God Nodes (most connected - your core abstractions)
1. `State` - 161 edges
2. `Config` - 109 edges
3. `NodeTable` - 92 edges
4. `Release` - 65 edges
5. `Deal` - 64 edges
6. `BlackRainTag` - 61 edges
7. `RulesBot` - 45 edges
8. `StrategyAgent` - 37 edges
9. `merge()` - 36 edges
10. `Analyzer` - 35 edges

## Surprising Connections (you probably didn't know these)
- `Safety (no lower file may loosen these)` --references--> `signature()`  [INFERRED]
  AGENTS.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Common commands` --references--> `signature()`  [INFERRED]
  handoff.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Trained bot (3-handed)` --references--> `signature()`  [INFERRED]
  poker-advisor/README.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Compatibility and rollout` --references--> `Game`  [INFERRED]
  multiway-cfr/docs/6max-plan.md → poker-advisor/src/trained.js
- `Compatibility and rollout` --references--> `applicability()`  [INFERRED]
  multiway-cfr/docs/6max-plan.md → poker-advisor/src/trained.js

## Import Cycles
- None detected.

## Communities (159 total, 32 thin omitted)

### Community 0 - "Config"
Cohesion: 0.07
Nodes (30): Checkpoints, Compatibility and rollout, What we have (`multiway-cfr`), signature(), add_to_league(), bench_key(), checkpoint_path(), _counter_duplicate() (+22 more)

### Community 1 - "pokerbench.py"
Cohesion: 0.06
Nodes (43): _cutoffs(), _decks(), draw_level(), _has_straight(), postflop_bucket(), preflop_bucket(), texture(), warm_up() (+35 more)

### Community 2 - "workflow.py"
Cohesion: 0.09
Nodes (42): available_ram_gb(), merge_ram_needed_gb(), _anchor_from_oldest_base(), base_meta_name(), base_name(), bases(), clean_name(), contrib_name() (+34 more)

### Community 3 - "standard_bots"
Cohesion: 0.05
Nodes (45): 6-max training plan: what to port from Pluribus, Compute budget (read this before planning any run), Decisions and open questions, Gaps, in the order I would close them, Not porting, Source of the numbers, What Pluribus did (blueprint, 6 players), Curve (+37 more)

### Community 4 - "scanner.test.js"
Cohesion: 0.05
Nodes (46): decodePngBuffer(), paeth(), zlib, assert, fixture(), path, readBands(), readTable() (+38 more)

### Community 5 - "random"
Cohesion: 0.09
Nodes (23): choose(), League, Score, Snapshot, EVPrior, stub_anchor(), test_anchor_plays_prior_row(), test_empty_pool_is_self_play() (+15 more)

### Community 6 - "test_cotrain.py"
Cohesion: 0.07
Nodes (26): FakeRelease, _final_iteration(), put(), _round_stub(), fake_run(), _start(), test_bad_contribution_is_set_aside(), test_checkpoints_cannot_run_code() (+18 more)

### Community 7 - "mirror.test.js"
Cohesion: 0.07
Nodes (18): assert, COVERED, FLOP, harness(), http, path, TABLE, test (+10 more)

### Community 8 - "multiway_cfr/game.py"
Cohesion: 0.08
Nodes (18): hard_rows(), match_attacker(), match_offtree(), match_offtree_policy(), offtree_config(), StrategyAgent, category(), Clock (+10 more)

### Community 9 - "blackrain.py"
Cohesion: 0.11
Nodes (15): behind(), _bet(), blackrain_tag(), _can_raise(), _combos(), _expand(), _fold(), opener_group() (+7 more)

### Community 10 - "NodeTable"
Cohesion: 0.06
Nodes (6): _add_table_increment(), _map_groups(), NodeTable, test_floor_regrets(), test_hash_grows_and_keeps_every_node(), test_a_new_action_count_gets_its_own_group_and_the_old_nodes_stay()

### Community 11 - "exploitability.py"
Cohesion: 0.09
Nodes (16): CFRTrainer, Node, _best_response_value(), walk(), exploitability(), _uniform(), current_player(), deals() (+8 more)

### Community 12 - "test_merge.py"
Cohesion: 0.10
Nodes (27): fingerprint(), merge(), write_checkpoint(), load_checkpoint(), save_checkpoint(), plain(), runs(), snapshot() (+19 more)

### Community 13 - "merge.py"
Cohesion: 0.12
Nodes (27): _abstraction_field(), add_increments(), _check_actions(), check_compatible(), _check_descendant(), _check_descendant_table(), _check_lineage(), describe() (+19 more)

### Community 14 - "Analyzer"
Cohesion: 0.10
Nodes (10): ActionTracker, assert, hero(), path, seat(), test, Analyzer, handKey() (+2 more)

### Community 15 - "vpip.test.js"
Cohesion: 0.15
Nodes (20): readVpip(), assert, fs, path, test, AGGRESSIVE, applyExploit(), bet() (+12 more)

### Community 16 - "time"
Cohesion: 0.09
Nodes (19): _refresh_ledger(), code_hash(), load(), main(), measure(), host_sample(), _linux_sample(), _mac_sample() (+11 more)

### Community 17 - "ref_node_test"
Cohesion: 0.07
Nodes (17): assert, fs, path, {spawnSync}, test, assert, chrome, {execSync} (+9 more)

### Community 18 - "export.py"
Cohesion: 0.13
Nodes (17): Step 2: merge and export on compact tables, check_signature(), _encode(), export(), export_checkpoint(), header(), _is_untrained(), load_pickle() (+9 more)

### Community 19 - "trained.js"
Cohesion: 0.07
Nodes (29): Bet-size menus, Cost, It is a new game, The 3bb open (`open_bb`), Build and run, Defaults and worker count, EV warm start, Experiment results (2026-12-10, sandbox, same seeds, same deals for every stream, 1,200 deals per point) (+21 more)

### Community 20 - "holdem_cfr/compare.py"
Cohesion: 0.17
Nodes (13): StrategyAgent, main(), report(), TranslatedPlayer, aggressive(), calling_station(), main(), match() (+5 more)

### Community 21 - "stats.py"
Cohesion: 0.15
Nodes (15): build(), _download_strategy(), ensure_anchor(), fetch(), fetch_slumbot(), _low_memory(), measure_in_subprocess(), measure_strength() (+7 more)

### Community 22 - "bot-vs-rules.js"
Cohesion: 0.09
Nodes (35): args, BOARD_LEN, bot, botAction(), CACHE_DIR, cacheFile(), CODE_HASH, fromAdvice() (+27 more)

### Community 23 - "LooseAggressive"
Cohesion: 0.11
Nodes (21): BlackRain-style regular and exploit promotion, Full-ring cutoff, Sources, Version 2: steals and the blinds (12 Dec 2026), Version 3: tracker numbers that look like real players (12 Dec 2026), What changed, Why, Comparability (+13 more)

### Community 24 - "checkpoint.py"
Cohesion: 0.14
Nodes (12): _convert(), expand(), is_packed(), load_table(), read_state(), to_table(), _write_chunk(), write_dict_stream() (+4 more)

### Community 25 - "train.py"
Cohesion: 0.14
Nodes (7): Scripted, Changes, _swap(), main(), _merge(), _train_here(), _work()

### Community 26 - "analyzer.js"
Cohesion: 0.12
Nodes (28): assert, c(), MANIAC, NIT, post(), pre(), run(), STATION (+20 more)

### Community 27 - "json"
Cohesion: 0.13
Nodes (16): edge(), build_doc(), _champion_rows(), fetch(), _load(), phase_trained(), rules_code_hash(), run() (+8 more)

### Community 28 - "ev-prior.js"
Cohesion: 0.08
Nodes (24): assert, bot, hole, test, assert, botFile, path, test (+16 more)

### Community 29 - "OpponentProfiler"
Cohesion: 0.13
Nodes (9): statOf(), sameName(), emptySeat(), markFacedRaise(), OpponentProfiler, showdownEntry(), showdownSummary(), streetOf() (+1 more)

### Community 30 - "GitHubError"
Cohesion: 0.07
Nodes (24): work(), fetch_static(), composite_ev(), field_ev(), _log(), measure_in_subprocess(), run(), _scorer_first_to_die() (+16 more)

### Community 31 - "branch.py"
Cohesion: 0.09
Nodes (20): hand_label(), best_by_group(), _chunk(), hand_group(), holdout(), main(), _mean_se(), play_from() (+12 more)

### Community 32 - "test_rulesets.py"
Cohesion: 0.10
Nodes (23): chunk(), doc(), first_raise(), monitor(), rows(), state_after(), test_cache_answers_repeated_spots_without_the_worker(), test_champion_rows_are_reused_only_for_the_same_settings() (+15 more)

### Community 33 - "session-review/cli.js"
Cohesion: 0.16
Nodes (23): defaultDir(), {execFile}, fs, logsIn(), main(), parseArgs(), path, pickLog() (+15 more)

### Community 34 - "mirror-advisor/cli.js"
Cohesion: 0.12
Nodes (24): describe(), {execFile}, fs, main(), makeBot(), makeProfiler(), parseArgs(), path (+16 more)

### Community 35 - "slumbot.py"
Cohesion: 0.15
Nodes (19): parse_card(), choose(), main(), parse_cards(), replay(), Replay, run(), summarise() (+11 more)

### Community 36 - "evaluate"
Cohesion: 0.13
Nodes (7): _board_category(), _draw(), _pair_strength(), strength(), evaluate(), _pack(), is_bluff()

### Community 37 - "recorder.js"
Cohesion: 0.14
Nodes (20): cards(), record(), record(), attachRecorder(), crypto, digest(), fresh(), fs (+12 more)

### Community 38 - "games/abstraction.py"
Cohesion: 0.10
Nodes (17): _cutoffs(), _decks(), _draw_level(), ehs(), _ehs_cutoffs(), postflop_bucket(), postflop_bucket_v2(), preflop_bucket() (+9 more)

### Community 39 - "names.test.js"
Cohesion: 0.11
Nodes (23): flagDuplicates(), scan(), readFrame(), withoutHole(), assert, FRAME, NAME_A, NAME_B (+15 more)

### Community 40 - "steps"
Cohesion: 0.07
Nodes (28): concurrency, GITHUB_TOKEN, default, description, type, force, jobs, sync (+20 more)

### Community 41 - "RulesBot"
Cohesion: 0.21
Nodes (8): _one(), page_timing(), rules_base_rows(), rules_rows(), phase_attacker(), phase_chunk(), phase_rules(), RulesBot

### Community 42 - "test_stats.py"
Cohesion: 0.10
Nodes (11): doc(), monitor(), no_slumbot(), test_anchor_prefers_oldest_shared_version(), test_build_keeps_host_history_bounded(), test_build_records_anchor_result_and_keeps_cached_slumbot(), test_build_scores_only_new_versions(), test_history_records_which_anchor_it_used() (+3 more)

### Community 43 - "make_scan_templates.py"
Cohesion: 0.21
Nodes (8): draw_card(), main(), make_case(), find_fonts(), main(), normalize(), render(), templates()

### Community 44 - "core.js"
Cohesion: 0.15
Nodes (28): Rulesets: trained bot vs the advisor's rules + EV model, act(), actingOrder(), anchorLadder(), bettorWeight(), buildClasses(), buildRange(), chenScore() (+20 more)

### Community 45 - "EVPrior"
Cohesion: 0.25
Nodes (10): MCCFR, PriorMismatch, first_infoset(), test_new_infoset_starts_at_prior(), test_prior_probabilities_are_smoothed_and_normalised(), test_refuses_other_abstraction_or_game(), test_seed_skips_a_row_with_the_wrong_action_count(), test_unknown_infoset_stays_uniform() (+2 more)

### Community 46 - "profiler.test.js"
Cohesion: 0.10
Nodes (26): assert, {EventEmitter}, frame(), fs, hero(), os, path, play() (+18 more)

### Community 47 - "runs.py"
Cohesion: 0.09
Nodes (13): Dashboard, Old histories, Run names: table-run-version, What a run is, assign(), champion(), describe(), file_digest() (+5 more)

### Community 48 - "pytest"
Cohesion: 0.14
Nodes (15): purify(), isolated_status_dir(), preflop(), test_label_raise_at_a_capped_node_counts_as_a_call_but_history_raises_are_dropped(), test_open_size_splits_between_the_two_nearest_tree_sizes(), test_postflop_heads_up_row_lands_on_the_hero_seat_and_history(), test_prior_file_loads_through_evprior_and_check_reports_agreement(), test_skipped_hero_and_impossible_lines_are_rejected() (+7 more)

### Community 49 - "audit.py"
Cohesion: 0.11
Nodes (12): _check_zero(), identity(), main(), _mean_se(), Owned, position(), replays(), report() (+4 more)

### Community 50 - "test_dashboard_page.py"
Cohesion: 0.14
Nodes (16): bot_doc(), monitor(), nine(), score(), test_a_version_passes_all_five_only_with_enough_deals_and_a_streak(), test_each_current_table_shows_its_training_speed(), test_every_bot_gets_a_row_of_play_stats_with_odd_numbers_marked(), test_lag_score_and_leak_columns_show() (+8 more)

### Community 51 - "ref_node_assert"
Cohesion: 0.14
Nodes (9): abstraction, assert, blueprint, fs, path, strategy, test, vectors (+1 more)

### Community 52 - "train_parallel.py"
Cohesion: 0.11
Nodes (14): exploitability(), initial_state(), initial_state(), main(), ExternalSamplingMCCFR, Node, main(), save_strategy() (+6 more)

### Community 53 - "table_eval.py"
Cohesion: 0.11
Nodes (16): _duplicate(), Overlay, _rule_table_duplicate(), _summary(), _chunk(), gains(), gains_adjusted(), Hybrid (+8 more)

### Community 54 - "test_table.py"
Cohesion: 0.18
Nodes (13): legacy(), solver(), test_a_delta_for_one_worker_reproduces_its_table(), test_checkpoint_layouts_are_interchangeable(), test_from_legacy_consume_empties_the_source(), test_legacy_stream_loads_like_a_plain_pickle(), test_mapping_interface(), test_packed_rejects_damage() (+5 more)

### Community 55 - "review.js"
Cohesion: 0.17
Nodes (25): correction(), blindOf(), category(), count(), {createHash}, events(), handClass(), heroAction() (+17 more)

### Community 56 - "Deal"
Cohesion: 0.12
Nodes (17): calling_station(), Deal, big_seat(), BiggerTable, allin_preflop(), test_attacker_exploits_a_calling_station(), test_equity_is_zero_sum_and_independent_of_the_fallen_board(), test_equity_lowers_the_spread_of_a_hand_result() (+9 more)

### Community 57 - "steps"
Cohesion: 0.09
Nodes (21): concurrency, jobs, measure, runs-on, steps, timeout-minutes, name, on (+13 more)

### Community 58 - "monitor.py"
Cohesion: 0.22
Nodes (9): ago(), chart(), computer_tiles(), duration(), pct(), rulesets_tab(), signed(), tile() (+1 more)

### Community 59 - "test_blackrain.py"
Cohesion: 0.15
Nodes (22): BlackRainTag, open_range(), cards(), combos(), deal(), _heads_up_flop(), play(), test_an_opener_continues_against_a_re_raise_with_a_share_of_its_range() (+14 more)

### Community 60 - "advisor-tests"
Cohesion: 0.10
Nodes (20): defaults, runs-on, steps, timeout-minutes, run, jobs, advisor-tests, name (+12 more)

### Community 61 - "Release"
Cohesion: 0.19
Nodes (3): Release, publish(), _exists()

### Community 62 - "sync_blueprint.py"
Cohesion: 0.18
Nodes (9): blueprint_header(), main(), render(), latest_meta(), main(), report(), ship(), shipped_iterations() (+1 more)

### Community 63 - "best_response_value"
Cohesion: 0.50
Nodes (3): best_response_value(), settle(), solve()

### Community 64 - "observations.test.js"
Cohesion: 0.12
Nodes (17): assert, cli(), deal, flop, fs, no, os, path (+9 more)

### Community 65 - "value-leak.js"
Cohesion: 0.13
Nodes (19): classOf(), args, BOARD, bot, cell(), HANDS, isRaise(), JSON_OUT (+11 more)

### Community 66 - "test_static_dashboard.py"
Cohesion: 0.18
Nodes (8): fake_entries(), monitor(), nine_scores(), test_static_page_before_cotraining_started(), test_static_page_lists_machines(), test_static_page_not_written_when_github_unreachable(), test_static_page_reads_the_nine_seat_history_from_the_release(), history()

### Community 67 - "run_card"
Cohesion: 0.13
Nodes (10): _has(), old_run(), per_hour(), rate_words(), reference_chart(), run_card(), run_chart(), score_boxes() (+2 more)

### Community 68 - "playstats.py"
Cohesion: 0.18
Nodes (6): Hosted dashboard, Leak checks and the LAG score, facing_half_pot(), observe(), _pct(), position()

### Community 69 - "amounts.js"
Cohesion: 0.26
Nodes (17): colourComponents(), cutInto(), digitComponents(), heroTest(), isUnitB(), parseAmount(), read(), readButtonWord() (+9 more)

### Community 70 - "scanner.js"
Cohesion: 0.22
Nodes (16): cardBox(), cornerGlyphs(), correlation(), findCardRuns(), inkColour(), inkComponents(), isInk(), matchGlyph() (+8 more)

### Community 71 - "core.test.js"
Cohesion: 0.12
Nodes (7): assert, CALL, ev(), F, rank(), test, X

### Community 72 - "Attacker"
Cohesion: 0.10
Nodes (7): Attacker, train_attacker(), rules_attacker_row(), champion_policy(), Exploiter, League, test_training_resumes_after_the_open_changes_to_3bb()

### Community 73 - "random"
Cohesion: 0.16
Nodes (15): initial_state(), test_attacker_beats_a_weak_trained_target(), test_all_in_runs_out_board(), test_an_unraised_pot_opens_to_three_big_blinds_plus_one_per_limper(), test_everyone_calls_to_showdown_three_handed(), test_fold_ends_hand_when_one_player_left(), test_random_playouts_conserve_chips(), test_training_creates_nodes_and_stays_valid() (+7 more)

### Community 74 - "hud.js"
Cohesion: 0.16
Nodes (14): Chip labels on mirror frames, Failures so far, and what each one taught, Mirror frames: the badge, the time bar, checks (src/hud.js), Rank acceptance, and what it was checked against, Reliability checklist (fixtures pinned in CI), Screenshot scanner: how it fails and how it is tested, brightComponents(), findPill() (+6 more)

### Community 75 - "render.js"
Cohesion: 0.32
Nodes (16): cardHtml(), cardsHtml(), controls(), date(), esc(), handRow(), htmlReport(), listItems() (+8 more)

### Community 76 - "ocr.js"
Cohesion: 0.14
Nodes (13): blueprintFile(), opt(), enlarge(), {execFile}, fs, os, path, recognizeName() (+5 more)

### Community 77 - "sys"
Cohesion: 0.13
Nodes (8): main(), rewrite(), set_options(), checkpoint_size(), main(), score(), train_step(), test_started_at_only_moves_with_the_phase()

### Community 78 - "NLHEState"
Cohesion: 0.13
Nodes (5): off_tree_action(), real_raise_target(), translate_raise(), policy(), NLHEState

### Community 79 - "math"
Cohesion: 0.14
Nodes (9): Gate, Strength evaluation (equity, best attacker, off-tree sizes), nearest_legal(), play_offtree(), sizer(), policy(), translate(), pot_odds_action() (+1 more)

### Community 80 - "translate_size"
Cohesion: 0.23
Nodes (7): harmonic_weight_low(), translate_size(), test_exact_tree_size_is_deterministic_and_input_order_is_irrelevant(), test_inside_picks_both_neighbours_with_the_formula_frequency(), test_outside_the_range_snaps_to_the_end_sizes(), test_weight_is_one_at_the_low_size_and_zero_at_the_high_size(), test_weight_matches_the_published_formula()

### Community 81 - "._traverse"
Cohesion: 0.24
Nodes (5): _play(), last(), choose(), watched(), three_handed()

### Community 82 - "ledger.py"
Cohesion: 0.18
Nodes (6): by_machine(), collect(), entry(), finished_time(), hourly(), when()

### Community 83 - "subprocess"
Cohesion: 0.10
Nodes (11): can_fork(), default_workers(), describe(), keep_awake(), max_infosets(), training_ram_needed_gb(), _run(), test_parallel_training_run_resumes() (+3 more)

### Community 84 - "dashboard.yml"
Cohesion: 0.07
Nodes (27): concurrency, COTRAIN_REPO, GITHUB_TOKEN, jobs, publish, name, on, push (+19 more)

### Community 85 - ".infoset"
Cohesion: 0.17
Nodes (7): lookup(), watched(), policy(), trained_headline(), test_overlay_plays_learned_rows_and_defers_everywhere_else(), test_agent_never_samples_a_purified_action(), test_lookup_prefers_the_row_with_the_offered_action_count()

### Community 86 - "test_audit.py"
Cohesion: 0.08
Nodes (17): Commands, multiway-cfr, Branch replay (`branch.py`), Is the 3-player bot's blind re-raise worth it? (branch replay, audit, a TAG that fights back), Score audit (`audit.py`), TAG that fights back (`styles.CounterTag`), always_raise(), CounterTag (+9 more)

### Community 87 - "test_runs.py"
Cohesion: 0.22
Nodes (6): legacy(), nine_max_history(), test_champion_is_the_last_promoted_version(), test_old_history_is_mapped_not_rewritten(), test_recorded_settings_continue_a_run_and_a_change_starts_the_next(), test_side_histories_are_found_by_name()

### Community 89 - "Training together on two computers"
Cohesion: 0.17
Nodes (9): A round of collaboration, Notes, One-time setup (friend), Training together on two computers, Workers, memory, keeping the PC awake, poker, Projects, Quick start (+1 more)

### Community 90 - "Project handoff"
Cohesion: 0.17
Nodes (11): Advisor in brief, Common commands, Goal, How the work is organised, Open gaps, Project handoff, PRs merged on 2026-12-12, Running infrastructure (+3 more)

### Community 91 - "Co-training: two computers, one bot"
Cohesion: 0.17
Nodes (11): Benchmark opponents and the strength index, Champion: keep the version with the best measured EV, Co-training: two computers, one bot, Friend (Windows), How it works (for reviewers), Jervis (Mac), Memory, Merging (+3 more)

### Community 92 - "merge"
Cohesion: 0.10
Nodes (19): concurrency, GITHUB_TOKEN, jobs, merge, env, runs-on, steps, timeout-minutes (+11 more)

### Community 94 - "headline"
Cohesion: 0.25
Nodes (7): _clear_win(), headline(), judge(), margin(), replace_checks(), score_box(), whole()

### Community 95 - "strength_index.py"
Cohesion: 0.29
Nodes (6): _clip(), index(), index_range(), slumbot_points(), vs_anchor_points(), vs_tag_points()

### Community 96 - "Config"
Cohesion: 0.11
Nodes (13): Counted, run_settings(), Config, size_menu(), sized_config(), _config(), load_strategy(), save_strategy() (+5 more)

### Community 97 - "Mirror advisor"
Cohesion: 0.18
Nodes (10): How it works, Main panel: trained bot (hybrid), rules + EV on the right, Mirror advisor, One-time Mac setup, Opponent actions (live), Opponent notes (live), Options, Session log (for review after play) (+2 more)

### Community 98 - "bot_table"
Cohesion: 0.20
Nodes (5): bot_table(), bots_section(), hands_words(), stat_cells(), strongest()

### Community 99 - "session-review.test.js"
Cohesion: 0.24
Nodes (8): assert, c(), cards(), fakeFrame(), fs, os, path, test

### Community 100 - "static_page"
Cohesion: 0.18
Nodes (6): collect_runs(), main(), render_static(), replace_card(), replace_section(), static_page()

### Community 101 - "State"
Cohesion: 0.09
Nodes (10): _fraction(), State, advisor_spot(), _nearest_raise(), resolve(), RulesWorker, spot_seed(), test_rules_bot_maps_engine_seats_to_advisor_positions_at_nine_seats() (+2 more)

### Community 102 - "test_branch.py"
Cohesion: 0.28
Nodes (4): _swap_others(), test_branches_replay_identically_whatever_ran_before(), test_every_branch_is_played_and_folding_costs_exactly_the_blind(), test_no_policy_reads_another_players_cards()

### Community 103 - "AGENTS.md"
Cohesion: 0.22
Nodes (7): Code graph, Git, Precedence, Roles and models, Safety (no lower file may loosen these), Tests, Toolchain

### Community 104 - "Handoff"
Cohesion: 0.25
Nodes (7): Context, Done criteria, Handoff, Receiver ack, Result, Return format, Task

### Community 105 - "settle"
Cohesion: 0.67
Nodes (4): newHand(), openRound(), settle(), equityShares()

### Community 106 - "warm_start.py"
Cohesion: 0.20
Nodes (6): Pieces, equity_policy(), _plain(), _probabilities(), _same_game(), _sigmoid()

### Community 107 - "scripts"
Cohesion: 0.29
Nodes (6): name, private, scripts, mirror-advisor, review, test

### Community 108 - "Session review"
Cohesion: 0.29
Nodes (6): Local data, Manual verification, Opponents, offline, Session review, What it cannot tell (shown as such, never guessed), What the report shows

### Community 109 - "Live opponent profiling (mirror advisor)"
Cohesion: 0.29
Nodes (6): How the counts become ranges, Known limits, Live opponent profiling (mirror advisor), Privacy and lifetime, Tests, What it does

### Community 110 - "make_amount_fixtures.py"
Cohesion: 0.29
Nodes (6): button_screen(), chip_label_screen(), draw_line(), main(), render(), stray_mark_screen()

### Community 111 - "Compact infoset storage"
Cohesion: 0.33
Nodes (5): Compact infoset storage, Files and compatibility, Layout, Measurements (4-core, 15 GB Linux box, 1 worker unless noted), Projected capacity on the 12 GB Oracle box

### Community 112 - "strength"
Cohesion: 0.33
Nodes (3): rows_chart(), strength(), x()

### Community 113 - "publish_dashboard.sh"
Cohesion: 0.53
Nodes (5): COTRAIN_REPO, heartbeat(), now(), publish(), publish_dashboard.sh script

### Community 114 - "coder.md"
Cohesion: 0.40
Nodes (4): Boundaries, Done when, Return format, Stop and ask when

### Community 115 - "planner.md"
Cohesion: 0.40
Nodes (4): Boundaries, Done when, Return format, Stop and ask when

### Community 116 - "reviewer.md"
Cohesion: 0.40
Nodes (4): Boundaries, Done when, Return format, Stop and ask when

### Community 117 - "tester.md"
Cohesion: 0.40
Nodes (4): Boundaries, Done when, Return format, Stop and ask when

### Community 118 - "holdem-cfr"
Cohesion: 0.40
Nodes (4): Commands, Conventions and gotchas, holdem-cfr, Layout

### Community 119 - "Luck-adjusted scores and the league field"
Cohesion: 0.40
Nodes (4): `--league N`: train against past versions, not only the latest, Luck-adjusted scores and the league field, `--luck-samples N`: take board luck out of the scores, Turning them on

### Community 120 - "html"
Cohesion: 0.29
Nodes (6): both(), hourly_chart(), hours(), local(), machines_tab(), status_of()

### Community 121 - "multiway-cfr"
Cohesion: 0.40
Nodes (4): Browser export, Design, Limits, multiway-cfr

### Community 125 - "start.sh"
Cohesion: 0.70
Nodes (4): fail(), PATH, pause(), start.sh script

### Community 127 - "holdem-cfr"
Cohesion: 0.50
Nodes (3): holdem-cfr, Layout, Limits

### Community 128 - "Value extraction: does the bot bet its strong hands? (2026-12-10)"
Cohesion: 0.50
Nodes (3): Result: the bot checks its monsters too often and bets them small, mostly on the flop and turn, Value extraction: does the bot bet its strong hands? (2026-12-10), What it means

### Community 129 - "poker-advisor"
Cohesion: 0.50
Nodes (3): Build and test, Conventions, poker-advisor

### Community 141 - "render"
Cohesion: 0.19
Nodes (8): contributions(), live_run(), memory_gb(), read(), render(), rounds(), sh(), trainer_pid()

### Community 142 - "gzip"
Cohesion: 0.36
Nodes (7): parse(), test_export_refuses_unsigned_or_mismatched_strategies(), test_export_writes_gzip(), test_header_carries_the_abstraction_constants(), test_pack_round_trips_and_drops_untrained_rows(), test_signed_and_trusted_exports_record_the_signature(), _write()

### Community 154 - "seats.js"
Cohesion: 0.39
Nodes (7): cardBackShare(), chipLabels(), markDealer(), readChipLabel(), readDealerButton(), readLabelGlyph(), readSeats()

## Knowledge Gaps
- **5 isolated node(s):** `COTRAIN_REPO`, `PATH`, `holdem-cfr`, `kuhn-cfr`, `multiway-cfr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1137 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **32 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Rulesets: trained bot vs the advisor's rules + EV model` connect `core.js` to `multiway_cfr/game.py`, `RulesBot`, `GitHubError`?**
  _High betweenness centrality (0.238) - this node is a cross-community bridge._
- **Are the 85 inferred relationships involving `State` (e.g. with `Attacker` and `_fraction()`) actually correct?**
  _`State` has 85 INFERRED edges - model-reasoned connections that need verification._
- **What connects `COTRAIN_REPO`, `PATH`, `holdem-cfr` to the rest of the system?**
  _5 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Config` be split into smaller, more focused modules?**
  _Cohesion score 0.06779661016949153 - nodes in this community are weakly interconnected._
- **Why does `head_to_head_chunk()` connect `multiway_cfr/game.py` to `Config`, `Config`, `State`, `RulesBot`, `core.js`, `.infoset`, `json`?**
  _High betweenness centrality (0.143) - this node is a cross-community bridge._
- **Are the 82 inferred relationships involving `Config` (e.g. with `Compatibility and rollout` and `What we have (`multiway-cfr`)`) actually correct?**
  _`Config` has 82 INFERRED edges - model-reasoned connections that need verification._
- **Should `pokerbench.py` be split into smaller, more focused modules?**
  _Cohesion score 0.055944055944055944 - nodes in this community are weakly interconnected._