# Graph Report - halibut  (2026-12-13)

## Corpus Check
- 245 files · ~217,461 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 6, .service 1, .timer 1)

## Summary
- 3067 nodes · 7672 edges · 149 communities (118 shown, 31 thin omitted)
- Extraction: 87% EXTRACTED · 13% INFERRED · 0% AMBIGUOUS · INFERRED: 1034 edges (avg confidence: 0.9)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `9c11ab6c`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Config
- pokerbench.py
- workflow.py
- adversaries.py
- scanner.test.js
- random
- test_cotrain.py
- mirror.test.js
- multiway_cfr/evaluate.py
- styles.py
- NodeTable
- exploitability.py
- test_merge.py
- merge.py
- Analyzer
- vpip.test.js
- os
- ref_node_assert
- export.py
- trained.js
- argparse
- stats.py
- bot-vs-rules.js
- botstats.py
- checkpoint.py
- train.py
- analyzer.js
- json
- ref_path
- OpponentProfiler
- pathlib
- branch.py
- test_rulesets.py
- session-review/cli.js
- mirror-advisor/cli.js
- slumbot.py
- blackrain.py
- recorder.js
- nlhe.py
- train_parallel.py
- steps
- RulesBot
- test_stats.py
- sys
- core.js
- MCCFR
- profiler.test.js
- runs.py
- pytest
- audit.py
- test_dashboard_page.py
- trained.test.js
- ExternalSamplingMCCFR
- windows.js
- test_luck_league.py
- review.js
- Deal
- steps
- monitor.py
- BlackRainTag
- advisor-tests
- Release
- sync_blueprint.py
- Rotating-opponent league
- observations.test.js
- value-leak.js
- test_static_dashboard.py
- run_card
- BlackRain-style regular and exploit promotion
- amounts.js
- scanner.js
- core.test.js
- Attacker
- test_abstraction.py
- hud.js
- render.js
- names.test.js
- exploit_unit.py
- NLHEState
- League
- test_snapshot_waits_while_a_promotion_is_half_done
- ledger.py
- subprocess
- dashboard.yml
- multiway_cfr/game.py
- test_runs.py
- test_champion.py
- Training together on two computers
- Project handoff
- Co-training: two computers, one bot
- cotrain-merge.yml
- LeducState
- headline
- strength_index.py
- Mirror advisor
- bot_table
- session-review.test.js
- static_page
- State
- test_branch.py
- AGENTS.md
- Handoff
- settle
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
- _ListMCCFR
- start.sh
- rules-worker.js
- holdem-cfr
- Value extraction: does the bot bet its strong hands? (2026-12-10)
- poker-advisor
- Dashboard publisher (Oracle VM `poker-train`)
- Hybrid bot: trained blueprint with the rules + EV model as a safety net (2026-12-10)
- poker-advisor
- benchmark_slumbot.sh
- kuhn-cfr/AGENTS.md
- kuhn-cfr/README.md
- run_training.sh
- cotrain/AGENTS.md
- replace-rules-ev.md
- find_token
- install.sh
- holdem-cfr
- kuhn-cfr
- multiway-cfr
- test_exploit_unit.py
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
10. `Analyzer` - 36 edges

## Surprising Connections (you probably didn't know these)
- `Safety (no lower file may loosen these)` --references--> `signature()`  [INFERRED]
  AGENTS.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Common commands` --references--> `signature()`  [INFERRED]
  handoff.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Trained bot (3-handed)` --references--> `signature()`  [INFERRED]
  poker-advisor/README.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `It is a new game` --references--> `translateRaise()`  [INFERRED]
  multiway-cfr/docs/bet-sizes.md → poker-advisor/src/trained.js
- `Off-tree bet sizes` --references--> `translateRaise()`  [INFERRED]
  multiway-cfr/docs/warm-start.md → poker-advisor/src/trained.js

## Import Cycles
- None detected.

## Communities (149 total, 31 thin omitted)

### Community 0 - "Config"
Cohesion: 0.05
Nodes (51): signature(), StrategyAgent, summarise(), add_to_league(), bench_key(), champion_policy(), checkpoint_path(), Counted (+43 more)

### Community 1 - "pokerbench.py"
Cohesion: 0.07
Nodes (31): parse_card(), agreement(), _apply(), build(), _cards(), _decide(), Decision, _label() (+23 more)

### Community 2 - "workflow.py"
Cohesion: 0.09
Nodes (43): merge_ram_needed_gb(), main(), _anchor_from_oldest_base(), _download_strategy(), base_meta_name(), base_name(), bases(), clean_name() (+35 more)

### Community 3 - "adversaries.py"
Cohesion: 0.09
Nodes (25): Exploit opponents (`--league-exploit`), sizer(), policy(), _ehs(), hand_equity(), pot_odds_action(), exploit_bots(), maniac() (+17 more)

### Community 4 - "scanner.test.js"
Cohesion: 0.06
Nodes (38): decodePngBuffer(), paeth(), zlib, assert, fixture(), path, readBands(), readTable() (+30 more)

### Community 5 - "random"
Cohesion: 0.07
Nodes (36): initial_state(), choose(), League, Score, Snapshot, EVPrior, test_all_in_runs_out_board(), test_everyone_calls_to_showdown_three_handed() (+28 more)

### Community 6 - "test_cotrain.py"
Cohesion: 0.06
Nodes (30): build_parser(), with_default_command(), FakeRelease, _final_iteration(), put(), _round_stub(), fake_run(), _start() (+22 more)

### Community 7 - "mirror.test.js"
Cohesion: 0.07
Nodes (18): assert, COVERED, FLOP, harness(), http, path, TABLE, test (+10 more)

### Community 8 - "multiway_cfr/evaluate.py"
Cohesion: 0.11
Nodes (15): hard_rows(), match_attacker(), match_offtree(), play_from(), measure(), measure_strength(), equity(), final_utilities() (+7 more)

### Community 9 - "styles.py"
Cohesion: 0.11
Nodes (8): behind(), _expand(), hand_label(), opener_group(), street_raisers(), top(), _scaled(), test_the_full_ring_cutoff_folds_k9o_but_short_handed_cutoffs_still_open_it()

### Community 10 - "NodeTable"
Cohesion: 0.06
Nodes (18): PRs merged on 2026-12-12, NodeTable, legacy(), solver(), test_a_delta_for_one_worker_reproduces_its_table(), test_floor_regrets(), test_from_legacy_consume_empties_the_source(), test_hash_grows_and_keeps_every_node() (+10 more)

### Community 11 - "exploitability.py"
Cohesion: 0.09
Nodes (16): CFRTrainer, Node, _best_response_value(), walk(), exploitability(), _uniform(), current_player(), deals() (+8 more)

### Community 12 - "test_merge.py"
Cohesion: 0.10
Nodes (29): fingerprint(), merge(), write_checkpoint(), load_checkpoint(), read_checkpoint(), save_checkpoint(), plain(), runs() (+21 more)

### Community 13 - "merge.py"
Cohesion: 0.10
Nodes (31): _abstraction_field(), add_increments(), _add_table_increment(), _check_actions(), check_compatible(), _check_descendant(), _check_descendant_table(), _check_lineage() (+23 more)

### Community 14 - "Analyzer"
Cohesion: 0.09
Nodes (10): ActionTracker, assert, hero(), path, seat(), test, Analyzer, handKey() (+2 more)

### Community 15 - "vpip.test.js"
Cohesion: 0.11
Nodes (27): cardBackShare(), chipLabels(), markDealer(), readChipLabel(), readDealerButton(), readLabelGlyph(), readSeats(), readVpip() (+19 more)

### Community 16 - "os"
Cohesion: 0.09
Nodes (17): available_ram_gb(), can_fork(), default_workers(), describe(), keep_awake(), max_infosets(), training_ram_needed_gb(), _beat() (+9 more)

### Community 17 - "ref_node_assert"
Cohesion: 0.05
Nodes (26): assert, bot, hole, test, assert, fs, path, {spawnSync} (+18 more)

### Community 18 - "export.py"
Cohesion: 0.06
Nodes (40): Step 2: merge and export on compact tables, _cutoffs(), _decks(), draw_level(), ehs(), _has_straight(), postflop_bucket(), preflop_bucket() (+32 more)

### Community 19 - "trained.js"
Cohesion: 0.06
Nodes (34): 6-max training plan: what to port from Pluribus, Compatibility and rollout, Compute budget (read this before planning any run), Decisions and open questions, Gaps, in the order I would close them, Not porting, Source of the numbers, What Pluribus did (blueprint, 6 players) (+26 more)

### Community 20 - "argparse"
Cohesion: 0.17
Nodes (13): StrategyAgent, main(), report(), TranslatedPlayer, aggressive(), calling_station(), main(), match() (+5 more)

### Community 21 - "stats.py"
Cohesion: 0.11
Nodes (19): build(), ensure_anchor(), fetch(), fetch_slumbot(), host_sample(), _linux_sample(), _low_memory(), _mac_sample() (+11 more)

### Community 22 - "bot-vs-rules.js"
Cohesion: 0.09
Nodes (35): args, BOARD_LEN, bot, botAction(), CACHE_DIR, cacheFile(), CODE_HASH, fromAdvice() (+27 more)

### Community 23 - "botstats.py"
Cohesion: 0.14
Nodes (16): Full-ring cutoff, Version 3: tracker numbers that look like real players (12 Dec 2026), Comparability, Cost on the training VM (2 cores, trainers running), Opponent pool, 10,000-deal scores, 3-max regulars and 7-seat scoring, What changed, Why, measure() (+8 more)

### Community 24 - "checkpoint.py"
Cohesion: 0.13
Nodes (11): _convert(), expand(), is_packed(), load_table(), read_state(), to_table(), _write_chunk(), write_dict_stream() (+3 more)

### Community 25 - "train.py"
Cohesion: 0.06
Nodes (21): Bet-size menus, Cost, The 3bb open (`open_bb`), run_settings(), size_menu(), sized_config(), Scripted, Changes (+13 more)

### Community 26 - "analyzer.js"
Cohesion: 0.12
Nodes (28): assert, c(), MANIAC, NIT, post(), pre(), run(), STATION (+20 more)

### Community 27 - "json"
Cohesion: 0.12
Nodes (16): code_hash(), load(), main(), _champion_rows(), fetch(), _load(), phase_trained(), rules_code_hash() (+8 more)

### Community 28 - "ref_path"
Cohesion: 0.12
Nodes (18): assert, botFile, path, test, BOARD, {fork}, fs, main() (+10 more)

### Community 29 - "OpponentProfiler"
Cohesion: 0.10
Nodes (18): statOf(), crop(), distance(), fingerprint(), inkBounds(), inkWeight(), isInk(), nameBox() (+10 more)

### Community 30 - "pathlib"
Cohesion: 0.08
Nodes (17): Gate, composite_ev(), field_ev(), _log(), measure_in_subprocess(), run(), _scorer_first_to_die(), should_promote() (+9 more)

### Community 31 - "branch.py"
Cohesion: 0.09
Nodes (20): Branch replay (`branch.py`), Is the 3-player bot's blind re-raise worth it? (branch replay, audit, a TAG that fights back), Score audit (`audit.py`), TAG that fights back (`styles.CounterTag`), lookup(), best_by_group(), _chunk(), hand_group() (+12 more)

### Community 32 - "test_rulesets.py"
Cohesion: 0.11
Nodes (21): chunk(), doc(), first_raise(), monitor(), rows(), state_after(), test_champion_rows_are_reused_only_for_the_same_settings(), test_composites_leave_the_attacker_out_until_the_rules_bot_has_one() (+13 more)

### Community 33 - "session-review/cli.js"
Cohesion: 0.16
Nodes (23): defaultDir(), {execFile}, fs, logsIn(), main(), parseArgs(), path, pickLog() (+15 more)

### Community 34 - "mirror-advisor/cli.js"
Cohesion: 0.12
Nodes (24): describe(), {execFile}, fs, main(), makeBot(), makeProfiler(), parseArgs(), path (+16 more)

### Community 35 - "slumbot.py"
Cohesion: 0.11
Nodes (22): off_tree_action(), real_raise_target(), translate_raise(), parse_card(), choose(), main(), parse_cards(), replay() (+14 more)

### Community 36 - "blackrain.py"
Cohesion: 0.08
Nodes (16): Hosted dashboard, Leak checks and the LAG score, _board_category(), _combos(), _draw(), open_range(), _pair_strength(), strength() (+8 more)

### Community 37 - "recorder.js"
Cohesion: 0.14
Nodes (20): cards(), record(), record(), attachRecorder(), crypto, digest(), fresh(), fs (+12 more)

### Community 38 - "nlhe.py"
Cohesion: 0.11
Nodes (17): _cutoffs(), _decks(), _draw_level(), ehs(), _ehs_cutoffs(), postflop_bucket(), postflop_bucket_v2(), preflop_bucket() (+9 more)

### Community 39 - "train_parallel.py"
Cohesion: 0.15
Nodes (7): initial_state(), Node, main(), save_strategy(), main(), merge(), _work()

### Community 40 - "steps"
Cohesion: 0.07
Nodes (28): concurrency, GITHUB_TOKEN, default, description, type, force, jobs, sync (+20 more)

### Community 41 - "RulesBot"
Cohesion: 0.06
Nodes (25): It is a new game, match_offtree_policy(), offtree_config(), category(), Clock, timed(), Disagreement, edge() (+17 more)

### Community 42 - "test_stats.py"
Cohesion: 0.08
Nodes (12): doc(), monitor(), no_slumbot(), test_anchor_prefers_oldest_shared_version(), test_build_keeps_host_history_bounded(), test_build_records_anchor_result_and_keeps_cached_slumbot(), test_build_scores_only_new_versions(), test_history_records_which_anchor_it_used() (+4 more)

### Community 43 - "sys"
Cohesion: 0.21
Nodes (8): draw_card(), main(), make_case(), find_fonts(), main(), normalize(), render(), templates()

### Community 44 - "core.js"
Cohesion: 0.17
Nodes (25): Rulesets: trained bot vs the advisor's rules + EV model, anchorLadder(), bettorWeight(), buildClasses(), buildRange(), chenScore(), classOf(), describeHand() (+17 more)

### Community 45 - "MCCFR"
Cohesion: 0.12
Nodes (17): Pieces, MCCFR, equity_policy(), _plain(), PriorMismatch, _probabilities(), _same_game(), _sigmoid() (+9 more)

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
Cohesion: 0.07
Nodes (19): Checkpoints, Commands, multiway-cfr, _check_zero(), identity(), main(), _mean_se(), Owned (+11 more)

### Community 50 - "test_dashboard_page.py"
Cohesion: 0.14
Nodes (16): bot_doc(), monitor(), nine(), score(), test_a_version_passes_all_five_only_with_enough_deals_and_a_streak(), test_each_current_table_shows_its_training_speed(), test_every_bot_gets_a_row_of_play_stats_with_odd_numbers_marked(), test_lag_score_and_leak_columns_show() (+8 more)

### Community 51 - "trained.test.js"
Cohesion: 0.14
Nodes (9): abstraction, assert, blueprint, fs, path, strategy, test, vectors (+1 more)

### Community 52 - "ExternalSamplingMCCFR"
Cohesion: 0.16
Nodes (10): best_response_value(), settle(), solve(), exploitability(), initial_state(), main(), ExternalSamplingMCCFR, test_mccfr_reduces_exploitability() (+2 more)

### Community 53 - "windows.js"
Cohesion: 0.18
Nodes (10): blueprintFile(), opt(), captureWindow(), {execFile}, fs, listWindows(), os, path (+2 more)

### Community 54 - "test_luck_league.py"
Cohesion: 0.21
Nodes (10): caller(), _promoted(), test_checked_down_hands_lose_nearly_all_their_luck(), test_field_is_a_league_of_the_champion_and_past_bots_when_on(), test_identical_play_still_scores_exactly_zero_with_the_adjustment(), test_league_keeps_the_newest_promoted_bots(), test_league_picks_one_member_per_seat_and_deal(), test_luck_adjustment_is_off_by_default_and_keeps_the_table_zero_sum() (+2 more)

### Community 55 - "review.js"
Cohesion: 0.17
Nodes (25): correction(), blindOf(), category(), count(), {createHash}, events(), handClass(), heroAction() (+17 more)

### Community 56 - "Deal"
Cohesion: 0.09
Nodes (20): calling_station(), Deal, big_seat(), BiggerTable, allin_preflop(), test_attacker_beats_a_weak_trained_target(), test_attacker_exploits_a_calling_station(), test_equity_is_zero_sum_and_independent_of_the_fallen_board() (+12 more)

### Community 57 - "steps"
Cohesion: 0.09
Nodes (21): concurrency, jobs, measure, runs-on, steps, timeout-minutes, name, on (+13 more)

### Community 58 - "monitor.py"
Cohesion: 0.17
Nodes (14): ago(), chart(), duration(), live_run(), memory_gb(), pct(), read(), render() (+6 more)

### Community 59 - "BlackRainTag"
Cohesion: 0.15
Nodes (22): blackrain_tag(), BlackRainTag, wet(), cards(), combos(), deal(), _heads_up_flop(), play() (+14 more)

### Community 60 - "advisor-tests"
Cohesion: 0.10
Nodes (20): defaults, runs-on, steps, timeout-minutes, run, jobs, advisor-tests, name (+12 more)

### Community 61 - "Release"
Cohesion: 0.19
Nodes (3): Release, publish(), _exists()

### Community 62 - "sync_blueprint.py"
Cohesion: 0.19
Nodes (9): blueprint_header(), main(), render(), latest_meta(), main(), report(), ship(), shipped_iterations() (+1 more)

### Community 63 - "Rotating-opponent league"
Cohesion: 0.29
Nodes (6): Curve, Flags, Pool, Result (2026-12-10, sandbox, one seed, 4 workers, 30k-hand prior, regret 30,000 / strategy 150, 1,200 deals per point), Rotating-opponent league, Rules of play

### Community 64 - "observations.test.js"
Cohesion: 0.12
Nodes (17): assert, cli(), deal, flop, fs, no, os, path (+9 more)

### Community 65 - "value-leak.js"
Cohesion: 0.14
Nodes (18): args, BOARD, bot, cell(), HANDS, isRaise(), JSON_OUT, main() (+10 more)

### Community 66 - "test_static_dashboard.py"
Cohesion: 0.18
Nodes (8): fake_entries(), monitor(), nine_scores(), test_static_page_before_cotraining_started(), test_static_page_lists_machines(), test_static_page_not_written_when_github_unreachable(), test_static_page_reads_the_nine_seat_history_from_the_release(), history()

### Community 67 - "run_card"
Cohesion: 0.12
Nodes (11): _has(), old_run(), per_hour(), rate_words(), reference_chart(), run_card(), run_chart(), score_boxes() (+3 more)

### Community 68 - "BlackRain-style regular and exploit promotion"
Cohesion: 0.33
Nodes (5): BlackRain-style regular and exploit promotion, Sources, Version 2: steals and the blinds (12 Dec 2026), What changed, Why

### Community 69 - "amounts.js"
Cohesion: 0.26
Nodes (17): colourComponents(), cutInto(), digitComponents(), heroTest(), isUnitB(), parseAmount(), read(), readButtonWord() (+9 more)

### Community 70 - "scanner.js"
Cohesion: 0.14
Nodes (23): cardBox(), cornerGlyphs(), correlation(), findCardRuns(), flagDuplicates(), inkColour(), inkComponents(), isInk() (+15 more)

### Community 71 - "core.test.js"
Cohesion: 0.12
Nodes (7): assert, CALL, ev(), F, rank(), test, X

### Community 72 - "Attacker"
Cohesion: 0.23
Nodes (4): Strength evaluation (equity, best attacker, off-tree sizes), Attacker, train_attacker(), test_training_resumes_after_the_open_changes_to_3bb()

### Community 73 - "test_abstraction.py"
Cohesion: 0.70
Nodes (4): cards(), test_evaluator_ordering(), test_preflop_buckets_cover_169_classes(), test_strong_hand_gets_higher_bucket_than_trash()

### Community 74 - "hud.js"
Cohesion: 0.16
Nodes (14): Chip labels on mirror frames, Failures so far, and what each one taught, Mirror frames: the badge, the time bar, checks (src/hud.js), Rank acceptance, and what it was checked against, Reliability checklist (fixtures pinned in CI), Screenshot scanner: how it fails and how it is tested, brightComponents(), findPill() (+6 more)

### Community 75 - "render.js"
Cohesion: 0.32
Nodes (16): cardHtml(), cardsHtml(), controls(), date(), esc(), handRow(), htmlReport(), listItems() (+8 more)

### Community 76 - "names.test.js"
Cohesion: 0.10
Nodes (18): assert, FRAME, NAME_A, NAME_B, path, pic, test, enlarge() (+10 more)

### Community 77 - "exploit_unit.py"
Cohesion: 0.43
Nodes (3): main(), rewrite(), set_options()

### Community 82 - "ledger.py"
Cohesion: 0.22
Nodes (6): by_machine(), collect(), entry(), finished_time(), hourly(), when()

### Community 83 - "subprocess"
Cohesion: 0.24
Nodes (7): checkpoint_size(), main(), score(), train_step(), git(), main(), snapshot_info()

### Community 84 - "dashboard.yml"
Cohesion: 0.07
Nodes (27): concurrency, COTRAIN_REPO, GITHUB_TOKEN, jobs, publish, name, on, push (+19 more)

### Community 86 - "multiway_cfr/game.py"
Cohesion: 0.13
Nodes (5): test_a_rule_table_scores_exactly_zero_against_itself(), test_audit_adds_up_to_the_scorers_number_on_the_same_deals(), test_play_stats_count_the_share_of_hands_won(), test_a_bot_that_never_bets_never_cbets_or_threebets(), test_counts_tell_an_aggressive_regular_from_a_passive_one()

### Community 87 - "test_runs.py"
Cohesion: 0.20
Nodes (7): legacy(), nine_max_history(), test_a_new_rules_version_starts_a_new_short_table_run_only(), test_champion_is_the_last_promoted_version(), test_old_history_is_mapped_not_rewritten(), test_recorded_settings_continue_a_run_and_a_change_starts_the_next(), test_side_histories_are_found_by_name()

### Community 89 - "Training together on two computers"
Cohesion: 0.17
Nodes (9): A round of collaboration, Notes, One-time setup (friend), Training together on two computers, Workers, memory, keeping the PC awake, poker, Projects, Quick start (+1 more)

### Community 90 - "Project handoff"
Cohesion: 0.18
Nodes (10): Advisor in brief, Common commands, Goal, How the work is organised, Open gaps, Project handoff, Running infrastructure, Subprojects (+2 more)

### Community 91 - "Co-training: two computers, one bot"
Cohesion: 0.17
Nodes (11): Benchmark opponents and the strength index, Champion: keep the version with the best measured EV, Co-training: two computers, one bot, Friend (Windows), How it works (for reviewers), Jervis (Mac), Memory, Merging (+3 more)

### Community 92 - "cotrain-merge.yml"
Cohesion: 0.10
Nodes (19): concurrency, GITHUB_TOKEN, jobs, merge, env, runs-on, steps, timeout-minutes (+11 more)

### Community 94 - "headline"
Cohesion: 0.25
Nodes (7): _clear_win(), headline(), judge(), margin(), replace_checks(), score_box(), whole()

### Community 95 - "strength_index.py"
Cohesion: 0.29
Nodes (6): _clip(), index(), index_range(), slumbot_points(), vs_anchor_points(), vs_tag_points()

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
Cohesion: 0.22
Nodes (6): collect_runs(), computer_tiles(), replace_card(), replace_section(), static_page(), zh_ago()

### Community 101 - "State"
Cohesion: 0.08
Nodes (24): _fraction(), nearest_legal(), play_offtree(), translate(), _bet(), _can_raise(), _fold(), _raise_to() (+16 more)

### Community 102 - "test_branch.py"
Cohesion: 0.29
Nodes (3): _swap_others(), test_branches_replay_identically_whatever_ran_before(), test_every_branch_is_played_and_folding_costs_exactly_the_blind()

### Community 103 - "AGENTS.md"
Cohesion: 0.22
Nodes (7): Code graph, Git, Precedence, Roles and models, Safety (no lower file may loosen these), Tests, Toolchain

### Community 104 - "Handoff"
Cohesion: 0.25
Nodes (7): Context, Done criteria, Handoff, Receiver ack, Result, Return format, Task

### Community 105 - "settle"
Cohesion: 0.29
Nodes (8): act(), actingOrder(), legalActions(), newHand(), nextToAct(), openRound(), settle(), equityShares()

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
Cohesion: 0.26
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

### Community 141 - "find_token"
Cohesion: 0.18
Nodes (7): contributions(), work(), fetch_static(), main(), _refresh_ledger(), render_static(), find_token()

## Knowledge Gaps
- **5 isolated node(s):** `holdem-cfr`, `kuhn-cfr`, `multiway-cfr`, `PATH`, `COTRAIN_REPO`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1141 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **31 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Rulesets: trained bot vs the advisor's rules + EV model` connect `core.js` to `RulesBot`, `pathlib`?**
  _High betweenness centrality (0.233) - this node is a cross-community bridge._
- **Are the 85 inferred relationships involving `State` (e.g. with `Attacker` and `_fraction()`) actually correct?**
  _`State` has 85 INFERRED edges - model-reasoned connections that need verification._
- **What connects `holdem-cfr`, `kuhn-cfr`, `multiway-cfr` to the rest of the system?**
  _5 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Config` be split into smaller, more focused modules?**
  _Cohesion score 0.04630214917825537 - nodes in this community are weakly interconnected._
- **Why does `head_to_head_chunk()` connect `RulesBot` to `Config`, `State`, `multiway_cfr/evaluate.py`, `core.js`, `json`?**
  _High betweenness centrality (0.129) - this node is a cross-community bridge._
- **Are the 82 inferred relationships involving `Config` (e.g. with `Compatibility and rollout` and `What we have (`multiway-cfr`)`) actually correct?**
  _`Config` has 82 INFERRED edges - model-reasoned connections that need verification._
- **Should `pokerbench.py` be split into smaller, more focused modules?**
  _Cohesion score 0.07049180327868852 - nodes in this community are weakly interconnected._