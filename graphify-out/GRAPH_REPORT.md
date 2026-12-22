# Graph Report - poker  (2026-12-22)

## Corpus Check
- 302 files · ~315,934 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 11 file(s) not represented in the graph (top: (none) 6, .service 3, .timer 2)

## Summary
- 4050 nodes · 10277 edges · 194 communities (160 shown, 34 thin omitted)
- Extraction: 86% EXTRACTED · 14% INFERRED · 0% AMBIGUOUS · INFERRED: 1442 edges (avg confidence: 0.9)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `b129f4ff`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- hand_spots.py
- pokerbench.py
- workflow.py
- hand_equity
- scanner.test.js
- League
- test_cotrain.py
- mirror.test.js
- leaks.py
- test_r6_cycle.py
- NodeTable
- exploitability.py
- test_merge.py
- merge.py
- Analyzer
- vpip.test.js
- time
- bot-panel.test.js
- export.py
- Game
- holdem_cfr/compare.py
- time
- bot-vs-rules.js
- BlackRainTag
- checkpoint.py
- Bet-size menus
- export_compare.py
- json
- ref_path
- OpponentProfiler
- multiway_cfr/evaluate.py
- Attacker
- test_rulesets.py
- session-review/cli.js
- mirror-advisor/cli.js
- slumbot.py
- blackrain.py
- recorder.js
- games/abstraction.py
- train_parallel.py
- steps
- RulesBot
- test_stats.py
- make_scan_templates.py
- core.js
- train.py
- profiler.test.js
- assign
- pytest
- audit.py
- test_dashboard_page.py
- playstats.py
- holdem_cfr/__main__.py
- rules_table.py
- ev-prior.js
- review.js
- random
- steps
- monitor.py
- test_blackrain.py
- advisor-tests
- replay
- pathlib
- Rotating-opponent league
- observations.test.js
- value-leak.js
- test_static_dashboard.py
- static_page
- BlackRain-style regular and exploit promotion
- amounts.js
- scanner.js
- core.test.js
- adversaries.py
- vpip.test.js
- hud.js
- session-review.test.js
- names.test.js
- _apply
- NLHEState
- exploit.py
- r6_cycle.py
- Exploiter
- ledger.py
- subprocess
- dashboard.yml
- test_exploit.py
- Deal
- test_runs.py
- test_champion.py
- README.md
- Project handoff
- Co-training: two computers, one bot
- cotrain-merge.yml
- LeducState
- focus_page
- strength_index.py
- session_bot.py
- Mirror advisor
- bot_table
- env
- test_hand_spots.py
- .top
- r6_publish_verified.py
- AGENTS.md
- Handoff
- Estimator
- machine.py
- scripts
- Session review
- Live opponent profiling (mirror advisor)
- RealPool
- steps
- translate_size
- publish_dashboard.sh
- coder.md
- planner.md
- reviewer.md
- tester.md
- holdem-cfr
- Luck-adjusted scores and the league field
- analyzer.js
- multiway-cfr
- State
- bot-chart.js
- _ListMCCFR
- start.sh
- rules-worker.js
- holdem-cfr
- Value extraction: does the bot bet its strong hands? (2026-12-10)
- poker-advisor
- Dashboard publisher (Oracle VM `poker-train`)
- Hybrid bot: trained blueprint with the rules + EV model as a safety net (2026-12-10)
- env
- publish
- benchmark_slumbot.sh
- kuhn-cfr/AGENTS.md
- kuhn-cfr/README.md
- run_training.sh
- cotrain/AGENTS.md
- replace-rules-ev.md
- row_html
- branch.py
- install.sh
- holdem-cfr
- kuhn-cfr
- multiway-cfr
- Sequential
- warmstart.py
- mirror-ui.test.js
- VM rollout: R6 score every six hours
- replace_checks
- steps
- postflop_decision
- 6-max training plan: what to port from Pluribus
- test_luck_league.py
- VM rollout: 6人-R4 (coarse spot keys, runouts, steadier rows, mix promotion) on poker-exploit6
- .legal_actions
- test_export.py
- multiway_cfr/cards.py
- phase
- with
- EV warm start
- BiggerTable
- score_boxes
- RulesWorker
- Start here (every agent, every session)
- VM rollout: lookup-table rules bot, PyPy, DCFR (poker-exploit6)
- r6-milestone-issuer.yml
- env
- Repository update log
- makeAbstraction
- multiway_cfr/agent.py
- append_scores
- Mac: paired comparison of the 6-max exports (15 Dec 2026)
- Protected one-time R6 milestone issuer
- VM rollout: hold promotion in poker-exploit6 (15 Dec 2026)
- Training together on two computers
- Opponent pool, 10,000-deal scores, 3-max regulars and 7-seat scoring
- html
- speed-test.sh
- Current poker handoff — 2026-12-22 (UTC)
- r4-test.sh
- hand-train.sh
- leak-compare.sh
- pypy-setup.sh
- session-bot.sh

## God Nodes (most connected - your core abstractions)
1. `State` - 229 edges
2. `Config` - 148 edges
3. `NodeTable` - 94 edges
4. `Deal` - 84 edges
5. `BlackRainTag` - 77 edges
6. `Release` - 67 edges
7. `RulesBot` - 63 edges
8. `Analyzer` - 41 edges
9. `score()` - 41 edges
10. `Exploiter` - 39 edges

## Surprising Connections (you probably didn't know these)
- `Common commands` --references--> `signature()`  [INFERRED]
  handoff.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Training the bot on your own hands, offline` --references--> `RealPool`  [INFERRED]
  poker-advisor/tools/session-review/README.md → multiway-cfr/src/multiway_cfr/styles.py
- `Safety (no lower file may loosen these)` --references--> `signature()`  [INFERRED]
  AGENTS.md → multiway-cfr/src/multiway_cfr/abstraction.py
- `Repo map` --references--> `AggroStation`  [INFERRED]
  CLAUDE.md → multiway-cfr/src/multiway_cfr/styles.py
- `Repo map` --references--> `CounterTag`  [INFERRED]
  CLAUDE.md → multiway-cfr/src/multiway_cfr/styles.py

## Import Cycles
- None detected.

## Communities (194 total, 34 thin omitted)

### Community 0 - "hand_spots.py"
Cohesion: 0.12
Nodes (13): compare(), held_out(), main(), merge(), parse_villains(), seated(), choose(), split() (+5 more)

### Community 1 - "pokerbench.py"
Cohesion: 0.25
Nodes (8): agreement(), build(), _load_nodes(), main(), _read(), Tally, _tally_chunk(), write_prior()

### Community 2 - "workflow.py"
Cohesion: 0.07
Nodes (49): AlreadyExists, Release, merge_ram_needed_gb(), main(), fetch(), publish(), _anchor_from_oldest_base(), upload_slumbot() (+41 more)

### Community 3 - "hand_equity"
Cohesion: 0.22
Nodes (14): Exploit opponents (`--league-exploit`), _ehs(), hand_equity(), exploit_bots(), maniac(), policy(), nit(), policy() (+6 more)

### Community 4 - "scanner.test.js"
Cohesion: 0.06
Nodes (41): decodePngBuffer(), paeth(), zlib, flagDuplicates(), scan(), assert, fixture(), path (+33 more)

### Community 5 - "League"
Cohesion: 0.11
Nodes (18): League, Score, Snapshot, test_empty_pool_is_self_play(), test_invalid_settings_rejected(), test_pool_keeps_last_k_snapshots(), test_round_robin_rotates_members_through_every_seat(), test_round_robin_seats_get_distinct_members_when_pool_allows() (+10 more)

### Community 6 - "test_cotrain.py"
Cohesion: 0.07
Nodes (25): FakeRelease, _final_iteration(), put(), _round_stub(), fake_run(), _start(), test_bad_contribution_is_set_aside(), test_checkpoints_cannot_run_code() (+17 more)

### Community 7 - "mirror.test.js"
Cohesion: 0.07
Nodes (23): assert, COVERED, FLOP, harness(), http, path, TABLE, test (+15 more)

### Community 8 - "leaks.py"
Cohesion: 0.07
Nodes (20): Checkpoints, Commands, multiway-cfr, load(), compare(), first_difference(), main(), read_strategy() (+12 more)

### Community 9 - "test_r6_cycle.py"
Cohesion: 0.18
Nodes (14): Kit, kit(), monitor(), test_a_finished_score_survives_a_crash_even_if_the_trainer_stopped(), test_a_full_cycle_publishes_one_row_with_no_private_strings(), test_a_negative_score_is_published_and_rows_only_append(), test_an_overlapping_cycle_does_nothing(), test_card_and_publication_check() (+6 more)

### Community 10 - "NodeTable"
Cohesion: 0.05
Nodes (20): PRs merged on 2026-12-12, NodeTable, NodeView, legacy(), solver(), test_a_delta_for_one_worker_reproduces_its_table(), test_floor_regrets(), test_from_legacy_consume_empties_the_source() (+12 more)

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
Cohesion: 0.07
Nodes (40): assert, c(), MANIAC, NIT, post(), pre(), run(), STATION (+32 more)

### Community 16 - "time"
Cohesion: 0.07
Nodes (25): contributions(), memory_gb(), read(), render(), rounds(), sh(), trainer_pid(), main() (+17 more)

### Community 17 - "bot-panel.test.js"
Cohesion: 0.28
Nodes (6): assert, bot, hole, test, botMeta(), botView()

### Community 18 - "export.py"
Cohesion: 0.13
Nodes (16): Step 2: merge and export on compact tables, max_infosets(), check_signature(), _encode(), export(), export_checkpoint(), header(), _is_untrained() (+8 more)

### Community 19 - "Game"
Cohesion: 0.15
Nodes (12): Off-tree bet sizes, advise(), applicability(), describeActions(), Game, loadBlueprint(), lookup(), parseBlueprint() (+4 more)

### Community 20 - "holdem_cfr/compare.py"
Cohesion: 0.16
Nodes (13): StrategyAgent, main(), report(), TranslatedPlayer, aggressive(), calling_station(), main(), match() (+5 more)

### Community 21 - "time"
Cohesion: 0.08
Nodes (27): Gate, composite_ev(), field_ev(), _log(), measure(), measure_in_subprocess(), run(), _scorer_first_to_die() (+19 more)

### Community 22 - "bot-vs-rules.js"
Cohesion: 0.08
Nodes (36): args, BOARD_LEN, bot, botAction(), CACHE_DIR, cacheFile(), CODE_HASH, equityShares() (+28 more)

### Community 23 - "BlackRainTag"
Cohesion: 0.08
Nodes (29): Training-side PRs merged 2026-12-13 to 2026-12-15, Full-ring cutoff, Version 3: tracker numbers that look like real players (12 Dec 2026), What changed, main(), BlackRainTag, always_raise(), policies() (+21 more)

### Community 24 - "checkpoint.py"
Cohesion: 0.16
Nodes (10): _convert(), expand(), is_packed(), load_table(), read_state(), to_table(), _write_chunk(), write_dict_stream() (+2 more)

### Community 25 - "Bet-size menus"
Cohesion: 0.50
Nodes (3): Bet-size menus, Cost, The 3bb open (`open_bb`)

### Community 26 - "export_compare.py"
Cohesion: 0.14
Nodes (12): _ci(), main(), make_bot(), mean_ci(), opponent(), paired(), peak_mb(), report() (+4 more)

### Community 27 - "json"
Cohesion: 0.09
Nodes (22): work(), fetch_static(), forward_benchmark_read(), _refresh_ledger(), render_static(), load(), edge(), find_token() (+14 more)

### Community 28 - "ref_path"
Cohesion: 0.04
Nodes (51): assert, fs, path, {spawnSync}, test, assert, test, assert (+43 more)

### Community 29 - "OpponentProfiler"
Cohesion: 0.10
Nodes (15): seat(), statOf(), sameName(), editWithin(), emptySeat(), lineOf(), markFacedRaise(), nameKey() (+7 more)

### Community 30 - "multiway_cfr/evaluate.py"
Cohesion: 0.09
Nodes (14): category(), Clock, timed(), Disagreement, head_to_head_chunk(), watched(), rules_base_rows(), rules_rows() (+6 more)

### Community 31 - "Attacker"
Cohesion: 0.15
Nodes (11): 3.1 Game and abstraction, 3.2 Training: per-seat best response against fixed opponents, 3.4 Naming, 3. How the bot is built (verify each point in the code), Attacker, rules_attacker_row(), _target(), test_decay_shrinks_regrets_and_sums_but_keeps_each_rows_best_action() (+3 more)

### Community 32 - "test_rulesets.py"
Cohesion: 0.09
Nodes (24): chunk(), doc(), first_raise(), monitor(), rows(), state_after(), test_cache_answers_repeated_spots_without_the_worker(), test_champion_rows_are_reused_only_for_the_same_settings() (+16 more)

### Community 33 - "session-review/cli.js"
Cohesion: 0.12
Nodes (31): positionNames(), defaultDir(), loadChart(), correction(), {execFile}, fs, logsIn(), main() (+23 more)

### Community 34 - "mirror-advisor/cli.js"
Cohesion: 0.06
Nodes (41): describe(), {execFile}, fs, main(), makeBot(), makeProfiler(), parseArgs(), path (+33 more)

### Community 35 - "slumbot.py"
Cohesion: 0.14
Nodes (20): real_raise_target(), parse_card(), choose(), main(), parse_cards(), replay(), Replay, run() (+12 more)

### Community 36 - "blackrain.py"
Cohesion: 0.07
Nodes (20): behind(), blackrain_tag(), _board_category(), _combos(), _draw(), _expand(), hand_label(), open_range() (+12 more)

### Community 37 - "recorder.js"
Cohesion: 0.11
Nodes (26): deal(), record(), assert, http, recorderRun(), test, record(), attachRecorder() (+18 more)

### Community 38 - "games/abstraction.py"
Cohesion: 0.11
Nodes (17): _cutoffs(), _decks(), _draw_level(), ehs(), _ehs_cutoffs(), postflop_bucket(), postflop_bucket_v2(), preflop_bucket() (+9 more)

### Community 39 - "train_parallel.py"
Cohesion: 0.19
Nodes (5): initial_state(), Node, main(), merge(), _work()

### Community 40 - "steps"
Cohesion: 0.07
Nodes (28): concurrency, GITHUB_TOKEN, default, description, type, force, jobs, sync (+20 more)

### Community 41 - "RulesBot"
Cohesion: 0.07
Nodes (29): StrategyAgent, _one(), page_timing(), collect(), phase_attacker(), phase_rules(), summarise(), champion_policy() (+21 more)

### Community 42 - "test_stats.py"
Cohesion: 0.07
Nodes (13): doc(), monitor(), no_slumbot(), test_anchor_prefers_oldest_shared_version(), test_build_keeps_host_history_bounded(), test_build_records_anchor_result_and_keeps_cached_slumbot(), test_build_scores_only_new_versions(), test_history_records_which_anchor_it_used() (+5 more)

### Community 43 - "make_scan_templates.py"
Cohesion: 0.12
Nodes (14): button_screen(), chip_label_screen(), draw_line(), main(), render(), stray_mark_screen(), draw_card(), main() (+6 more)

### Community 44 - "core.js"
Cohesion: 0.14
Nodes (31): Rulesets: trained bot vs the advisor's rules + EV model, act(), actingOrder(), anchorLadder(), bettorWeight(), buildClasses(), buildRange(), chenScore() (+23 more)

### Community 45 - "train.py"
Cohesion: 0.06
Nodes (30): Compact infoset storage, Files and compatibility, Layout, Measurements (4-core, 15 GB Linux box, 1 worker unless noted), Projected capacity on the 12 GB Oracle box, Pieces, choose(), Scripted (+22 more)

### Community 46 - "profiler.test.js"
Cohesion: 0.13
Nodes (18): assert, {EventEmitter}, frame(), fs, hero(), os, path, play() (+10 more)

### Community 47 - "assign"
Cohesion: 0.09
Nodes (13): Dashboard, Old histories, Run names: table-run-version, What a run is, assign(), champion(), describe(), file_digest() (+5 more)

### Community 48 - "pytest"
Cohesion: 0.08
Nodes (23): purify(), isolated_status_dir(), group(), monitor(), row(), test_bench_and_actual_counts_prevent_mixed_averages(), test_focused_static_page(), test_incumbent_is_score_time_same_history_only() (+15 more)

### Community 49 - "audit.py"
Cohesion: 0.12
Nodes (12): _check_zero(), identity(), main(), _mean_se(), Owned, _play(), last(), watched() (+4 more)

### Community 50 - "test_dashboard_page.py"
Cohesion: 0.13
Nodes (19): bot_doc(), monitor(), nine(), score(), test_a_version_passes_all_five_only_with_enough_deals_and_a_streak(), test_aggro_score_and_sizing_tells_show(), test_each_current_table_shows_its_training_speed(), test_every_bot_gets_a_row_of_play_stats_with_odd_numbers_marked() (+11 more)

### Community 51 - "playstats.py"
Cohesion: 0.13
Nodes (11): Reading scores, Hosted dashboard, Leak checks and the LAG score, final_utilities(), facing_half_pot(), is_bluff(), observe(), _pct() (+3 more)

### Community 52 - "holdem_cfr/__main__.py"
Cohesion: 0.13
Nodes (12): best_response_value(), settle(), solve(), exploitability(), initial_state(), main(), ExternalSamplingMCCFR, main() (+4 more)

### Community 53 - "rules_table.py"
Cohesion: 0.06
Nodes (37): _cutoffs(), _decks(), draw_level(), ehs(), _ehs(), _has_straight(), postflop_bucket(), preflop_bucket() (+29 more)

### Community 54 - "ev-prior.js"
Cohesion: 0.16
Nodes (14): assert, botFile, path, test, BOARD, {fork}, fs, main() (+6 more)

### Community 55 - "review.js"
Cohesion: 0.13
Nodes (36): firstResponseUnclear(), fs, http, PAGE, path, report(), exportHand(), blindOf() (+28 more)

### Community 56 - "random"
Cohesion: 0.05
Nodes (40): initial_state(), size_menu(), test_attacker_beats_a_weak_trained_target(), test_a_wide_table_plays_to_the_end(), test_menu_survives_a_json_round_trip_and_tells_menus_apart(), test_offtree_sizes_do_not_duplicate_labels_the_wide_menu_already_has(), test_play_stats_count_the_share_of_hands_won(), _first_flop() (+32 more)

### Community 57 - "steps"
Cohesion: 0.09
Nodes (21): concurrency, jobs, measure, runs-on, steps, timeout-minutes, name, on (+13 more)

### Community 58 - "monitor.py"
Cohesion: 0.10
Nodes (18): ago(), both(), chart(), duration(), hours(), live_run(), local(), machines_tab() (+10 more)

### Community 59 - "test_blackrain.py"
Cohesion: 0.21
Nodes (18): cards(), combos(), deal(), _heads_up_flop(), play(), test_an_opener_continues_against_a_re_raise_with_a_share_of_its_range(), test_beats_simple_bots_and_is_deterministic(), test_cbets_dry_boards_and_gives_up_wet_ones_with_nothing() (+10 more)

### Community 60 - "advisor-tests"
Cohesion: 0.10
Nodes (20): defaults, runs-on, steps, timeout-minutes, run, jobs, advisor-tests, name (+12 more)

### Community 61 - "replay"
Cohesion: 0.14
Nodes (9): parse_card(), alive_after(), folded_preflop(), idle(), kind(), make_deal(), raise_action(), replay() (+1 more)

### Community 62 - "pathlib"
Cohesion: 0.06
Nodes (19): main(), rewrite(), set_options(), main(), code_hash(), _DropAuthOnRedirect, build_parser(), with_default_command() (+11 more)

### Community 63 - "Rotating-opponent league"
Cohesion: 0.29
Nodes (6): Curve, Flags, Pool, Result (2026-12-10, sandbox, one seed, 4 workers, 30k-hand prior, regret 30,000 / strategy 150, 1,200 deals per point), Rotating-opponent league, Rules of play

### Community 64 - "observations.test.js"
Cohesion: 0.06
Nodes (29): assert, cards(), cli(), deal, flop, fs, no, noManualInStats() (+21 more)

### Community 65 - "value-leak.js"
Cohesion: 0.14
Nodes (18): args, BOARD, bot, cell(), HANDS, isRaise(), JSON_OUT, main() (+10 more)

### Community 66 - "test_static_dashboard.py"
Cohesion: 0.18
Nodes (8): fake_entries(), monitor(), nine_scores(), test_static_page_before_cotraining_started(), test_static_page_lists_machines(), test_static_page_not_written_when_github_unreachable(), test_static_page_reads_the_nine_seat_history_from_the_release(), history()

### Community 67 - "static_page"
Cohesion: 0.13
Nodes (11): computer_tiles(), charts(), old_run(), per_hour(), rate_words(), reference_chart(), run_card(), run_chart() (+3 more)

### Community 68 - "BlackRain-style regular and exploit promotion"
Cohesion: 0.33
Nodes (5): BlackRain-style regular and exploit promotion, Sources, Version 2: steals and the blinds (12 Dec 2026), What changed, Why

### Community 69 - "amounts.js"
Cohesion: 0.26
Nodes (17): colourComponents(), cutInto(), digitComponents(), heroTest(), isUnitB(), parseAmount(), read(), readButtonWord() (+9 more)

### Community 70 - "scanner.js"
Cohesion: 0.22
Nodes (16): cardBox(), cornerGlyphs(), correlation(), findCardRuns(), inkColour(), inkComponents(), isInk(), matchGlyph() (+8 more)

### Community 71 - "core.test.js"
Cohesion: 0.12
Nodes (7): assert, CALL, ev(), F, rank(), test, X

### Community 72 - "adversaries.py"
Cohesion: 0.12
Nodes (14): It is a new game, Strength evaluation (equity, best attacker, off-tree sizes), hard_rows(), match_attacker(), match_offtree(), match_offtree_policy(), nearest_legal(), offtree_config() (+6 more)

### Community 73 - "vpip.test.js"
Cohesion: 0.18
Nodes (12): cardBackShare(), chipLabels(), markDealer(), readChipLabel(), readDealerButton(), readLabelGlyph(), readSeats(), readVpip() (+4 more)

### Community 74 - "hud.js"
Cohesion: 0.16
Nodes (14): Chip labels on mirror frames, Failures so far, and what each one taught, Mirror frames: the badge, the time bar, checks (src/hud.js), Rank acceptance, and what it was checked against, Reliability checklist (fixtures pinned in CI), Screenshot scanner: how it fails and how it is tested, brightComponents(), findPill() (+6 more)

### Community 75 - "session-review.test.js"
Cohesion: 0.09
Nodes (46): assert, assertInterrupted(), c(), cards(), fakeFrame(), foldedHand(), fs, opening() (+38 more)

### Community 76 - "names.test.js"
Cohesion: 0.15
Nodes (16): assert, FRAME, NAME_A, NAME_B, path, pic, test, crop() (+8 more)

### Community 77 - "_apply"
Cohesion: 0.23
Nodes (4): _apply(), _label_weights(), _replay_preflop(), Shadow

### Community 78 - "NLHEState"
Cohesion: 0.14
Nodes (4): off_tree_action(), translate_raise(), policy(), NLHEState

### Community 79 - "exploit.py"
Cohesion: 0.05
Nodes (41): Next round: 6人-R4 (built 15 Dec, rollout `docs/vm-rollout-r4.md`), 3.3 Scoring, add_to_league(), _aggro_duplicate(), backfill_replay(), beats_field_where_it_counts(), bench_key(), _counter_duplicate() (+33 more)

### Community 80 - "r6_cycle.py"
Cohesion: 0.14
Nodes (18): atomic_write(), _check(), Cycle, encode(), fetch(), import_outbox(), load_kit(), main() (+10 more)

### Community 81 - "Exploiter"
Cohesion: 0.07
Nodes (31): calling_station(), checkpoint_path(), Exploiter, is_tie(), Preference, preference_of(), _preference_setting(), snapshot() (+23 more)

### Community 82 - "ledger.py"
Cohesion: 0.22
Nodes (6): by_machine(), collect(), entry(), finished_time(), hourly(), when()

### Community 83 - "subprocess"
Cohesion: 0.14
Nodes (12): trainer_active(), checkpoint_size(), main(), score(), train_step(), _git(), page_url(), publish() (+4 more)

### Community 84 - "dashboard.yml"
Cohesion: 0.14
Nodes (13): concurrency, name, on, push, repository_dispatch, schedule, workflow_dispatch, permissions (+5 more)

### Community 85 - "test_exploit.py"
Cohesion: 0.07
Nodes (19): standard_bots(), _fake_trainer(), _row(), test_aggro_share_comes_last_before_the_field_and_plays_a_hand(), test_base_tag_puts_the_regular_in_the_unlearned_spots(), test_drop_ties_leaves_a_row_with_two_best_actions_to_the_base(), test_fetch_history_reads_the_asset_for_the_table_size(), test_nine_seat_score_adds_the_blackrain_table() (+11 more)

### Community 86 - "Deal"
Cohesion: 0.09
Nodes (23): Deal, allin_preflop(), _six_max_turn_allin(), test_all_in_settlement_keeps_folded_cards_out_of_the_deck(), test_equity_is_zero_sum_and_independent_of_the_fallen_board(), test_equity_lowers_the_spread_of_a_hand_result(), test_equity_matches_actual_result_when_the_board_is_complete(), test_exact_river_settles_a_turn_all_in_exactly_for_any_seed() (+15 more)

### Community 87 - "test_runs.py"
Cohesion: 0.07
Nodes (23): Compatibility and rollout, What we have (`multiway-cfr`), signature(), Counted, run_settings(), Config, sized_config(), _config() (+15 more)

### Community 89 - "README.md"
Cohesion: 0.22
Nodes (4): poker, Projects, Quick start, Working on this together

### Community 90 - "Project handoff"
Cohesion: 0.18
Nodes (11): Advisor in brief, Common commands, Goal, How the work is organised, Open gaps, Project handoff, Running infrastructure, Subprojects (+3 more)

### Community 91 - "Co-training: two computers, one bot"
Cohesion: 0.17
Nodes (11): Benchmark opponents and the strength index, Champion: keep the version with the best measured EV, Co-training: two computers, one bot, Friend (Windows), How it works (for reviewers), Jervis (Mac), Memory, Merging (+3 more)

### Community 92 - "cotrain-merge.yml"
Cohesion: 0.10
Nodes (19): concurrency, GITHUB_TOKEN, jobs, merge, env, runs-on, steps, timeout-minutes (+11 more)

### Community 94 - "focus_page"
Cohesion: 0.17
Nodes (12): collect_runs(), fixed_deals_card(), focus_chart(), focus_comparable(), focus_incumbent(), focus_opponents(), focus_page(), focus_score() (+4 more)

### Community 95 - "strength_index.py"
Cohesion: 0.29
Nodes (6): _clip(), index(), index_range(), slumbot_points(), vs_anchor_points(), vs_tag_points()

### Community 96 - "session_bot.py"
Cohesion: 0.24
Nodes (9): bench(), Bot, bot_line(), value(), load_bot(), main(), report(), run() (+1 more)

### Community 97 - "Mirror advisor"
Cohesion: 0.18
Nodes (10): How it works, Main panel: trained bot (hybrid), rules + EV on the right, Mirror advisor, One-time Mac setup, Opponent actions (live), Opponent notes (live), Options, Session log (for review after play) (+2 more)

### Community 98 - "bot_table"
Cohesion: 0.14
Nodes (8): bot_table(), bots_section(), hands_words(), size_words(), sizing_card(), sizing_tells(), stat_cells(), strongest()

### Community 99 - "env"
Cohesion: 0.08
Nodes (25): env, if, runs-on, steps, timeout-minutes, GH_TOKEN, POKER_R6_INGRESS_ENABLED, POKER_R6_SENDER_ID (+17 more)

### Community 100 - "test_hand_spots.py"
Cohesion: 0.16
Nodes (13): test_a_new_choice_must_lead_the_old_one_by_the_margin(), test_holdout_is_stable_and_about_the_share(), test_real_pool_plays_loose_and_aggressive(), test_spot_seats_the_player_and_empty_seats_fold(), Fixed, heads_up(), seat(), test_hands_that_cannot_be_placed_are_left_out_with_a_reason() (+5 more)

### Community 101 - ".top"
Cohesion: 0.13
Nodes (9): _fraction(), _bet(), _can_raise(), _fold(), _raise_to(), strength(), action_names(), AggroStation (+1 more)

### Community 102 - "r6_publish_verified.py"
Cohesion: 0.17
Nodes (28): append_handoff(), canonical(), decoded(), fields(), hex64(), int_range(), json_read(), main() (+20 more)

### Community 103 - "AGENTS.md"
Cohesion: 0.25
Nodes (7): Code graph, Git, Precedence, Roles and models, Safety (no lower file may loosen these), Tests, Toolchain

### Community 104 - "Handoff"
Cohesion: 0.25
Nodes (7): Context, Done criteria, Handoff, Receiver ack, Result, Return format, Task

### Community 105 - "Estimator"
Cohesion: 0.19
Nodes (5): advisor_line(), advisor_target(), Estimator, share_of_pot(), Turn

### Community 106 - "machine.py"
Cohesion: 0.19
Nodes (6): available_ram_gb(), can_fork(), default_workers(), describe(), keep_awake(), training_ram_needed_gb()

### Community 107 - "scripts"
Cohesion: 0.29
Nodes (6): name, private, scripts, mirror-advisor, review, test

### Community 108 - "Session review"
Cohesion: 0.17
Nodes (11): A fixed benchmark on your own hands, Local data, Manual verification, Next to the trained bot (preflop), Opponents, offline, Results report, Session review, The bot over every hand, offline (+3 more)

### Community 109 - "Live opponent profiling (mirror advisor)"
Cohesion: 0.29
Nodes (6): How the counts become ranges, Known limits, Live opponent profiling (mirror advisor), Privacy and lifetime, Tests, What it does

### Community 110 - "RealPool"
Cohesion: 0.15
Nodes (11): 1. Goal and constraints, 2. Repo map, 4. History and results (quoted from the project's records), 5. Known weaknesses (the project's own list), 6. Open PRs and open questions, 7. What we want you to check, Review brief: the multiway poker bot project, RealPool (+3 more)

### Community 111 - "steps"
Cohesion: 0.11
Nodes (17): runs-on, steps, timeout-minutes, BASE, jobs, claude-md-check, name, on (+9 more)

### Community 112 - "translate_size"
Cohesion: 0.19
Nodes (8): _soft(), harmonic_weight_low(), translate_size(), test_exact_tree_size_is_deterministic_and_input_order_is_irrelevant(), test_inside_picks_both_neighbours_with_the_formula_frequency(), test_outside_the_range_snaps_to_the_end_sizes(), test_weight_is_one_at_the_low_size_and_zero_at_the_high_size(), test_weight_matches_the_published_formula()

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

### Community 120 - "analyzer.js"
Cohesion: 0.10
Nodes (28): assert, path, SHEET, test, assert, test, CHOICES, WAITING (+20 more)

### Community 121 - "multiway-cfr"
Cohesion: 0.40
Nodes (4): Browser export, Design, Limits, multiway-cfr

### Community 122 - "State"
Cohesion: 0.07
Nodes (13): choose(), infoset_parts(), State, action_name(), hand(), situation(), advisor_spot(), _nearest_raise() (+5 more)

### Community 123 - "bot-chart.js"
Cohesion: 0.18
Nodes (12): assert, chart, test, BIG_OPEN, botFor(), CATEGORY, categoryOf(), fs (+4 more)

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

### Community 132 - "env"
Cohesion: 0.12
Nodes (16): POKER_R6_INGRESS_ENABLED, POKER_R6_SENDER_ID, POKER_R6_SIGNING_PUBLIC_KEY, POKER_R6_SIGNING_PUBLIC_KEY_SHA256, POKER_R6_VERIFIER_SHA256, R6_APP_CLIENT_ID, R6_APP_ID, R6_APP_INSTALLATION_ID (+8 more)

### Community 133 - "publish"
Cohesion: 0.14
Nodes (14): COTRAIN_REPO, GITHUB_TOKEN, jobs, publish, env, runs-on, steps, timeout-minutes (+6 more)

### Community 141 - "row_html"
Cohesion: 0.40
Nodes (3): r6_cycle_card(), cell(), row_html()

### Community 142 - "branch.py"
Cohesion: 0.09
Nodes (19): Branch replay (`branch.py`), Is the 3-player bot's blind re-raise worth it? (branch replay, audit, a TAG that fights back), Score audit (`audit.py`), TAG that fights back (`styles.CounterTag`), best_by_group(), _chunk(), hand_group(), holdout() (+11 more)

### Community 154 - "Sequential"
Cohesion: 0.18
Nodes (6): constant(), Sequential, false_stop_rate(), test_an_early_stop_plays_the_first_deals_of_the_full_score(), test_constants_keep_the_overall_error_at_five_percent(), test_stops_only_on_looks_and_before_the_cap()

### Community 155 - "warmstart.py"
Cohesion: 0.24
Nodes (6): main(), move_checkpoint(), move_key(), move_rows(), seat_map(), warm_start()

### Community 156 - "mirror-ui.test.js"
Cohesion: 0.10
Nodes (15): assert, flop, overlay(), posts, test, assert, chrome, {execSync} (+7 more)

### Community 157 - "VM rollout: R6 score every six hours"
Cohesion: 0.18
Nodes (10): `$B/r6-auto-score-v1/AUTHORIZED` (written by Jervis), `$B/r6-auto-score-v1/profile.json` (owner-only; written by Jervis, or by Claude only after Jervis says so), Before anything (all must be true), Marker (`install_policy`, written by Jervis: it is the scoring approval), Rollback, Staged kit assets (as `ops/vm-pilot.sh` stages them), Steps (after the above), Success checks (+2 more)

### Community 158 - "replace_checks"
Cohesion: 0.25
Nodes (7): _clear_win(), headline(), judge(), margin(), replace_checks(), score_box(), whole()

### Community 159 - "steps"
Cohesion: 0.17
Nodes (12): milestone, environment, if, runs-on, steps, timeout-minutes, id, if (+4 more)

### Community 160 - "postflop_decision"
Cohesion: 0.30
Nodes (11): _cards(), _decide(), Decision, _label(), _postflop_action(), postflop_decision(), _preflop_action(), preflop_decision() (+3 more)

### Community 161 - "6-max training plan: what to port from Pluribus"
Cohesion: 0.25
Nodes (7): 6-max training plan: what to port from Pluribus, Compute budget (read this before planning any run), Decisions and open questions, Gaps, in the order I would close them, Not porting, Source of the numbers, What Pluribus did (blueprint, 6 players)

### Community 162 - "test_luck_league.py"
Cohesion: 0.21
Nodes (10): caller(), _promoted(), test_checked_down_hands_lose_nearly_all_their_luck(), test_field_is_a_league_of_the_champion_and_past_bots_when_on(), test_identical_play_still_scores_exactly_zero_with_the_adjustment(), test_league_keeps_the_newest_promoted_bots(), test_league_picks_one_member_per_seat_and_deal(), test_luck_adjustment_is_off_by_default_and_keeps_the_table_zero_sum() (+2 more)

### Community 163 - "VM rollout: 6人-R4 (coarse spot keys, runouts, steadier rows, mix promotion) on poker-exploit6"
Cohesion: 0.20
Nodes (9): 1. Pull and look, 2. Stop and back up everything (the restore point), 3. The 10-minute test (old keys vs new keys side by side), 4. Move the R3 learned rows aside (from-zero restart of the 6-max layer), 5. New unit and start, 6. What success looks like (check 15 minutes after the start, then after the first score, about 2 hours), 7. Rollback (crash loop, memory, anything broken): back to R3 exactly as it was, 8. Report to Jervis (+1 more)

### Community 164 - ".legal_actions"
Cohesion: 0.09
Nodes (18): Repo map, lookup(), coarse_history(), _dummy(), infoset(), _live_history(), _prior(), row_for() (+10 more)

### Community 165 - "test_export.py"
Cohesion: 0.25
Nodes (9): rounded_average(), parse(), test_export_from_a_compact_table_matches_the_strategy_dict_export(), test_export_refuses_unsigned_or_mismatched_strategies(), test_export_writes_gzip(), test_header_carries_the_abstraction_constants(), test_pack_round_trips_and_drops_untrained_rows(), test_signed_and_trusted_exports_record_the_signature() (+1 more)

### Community 166 - "multiway_cfr/cards.py"
Cohesion: 0.27
Nodes (5): _pack(), cards(), test_evaluator_ordering(), test_preflop_buckets_cover_169_classes(), test_strong_hand_gets_higher_bucket_than_trash()

### Community 167 - "phase"
Cohesion: 0.22
Nodes (9): phase, on, workflow_dispatch, default, description, options, required, type (+1 more)

### Community 168 - "with"
Cohesion: 0.22
Nodes (9): with, client-id, owner, permission-contents, persist-credentials, private-key, ref, repositories (+1 more)

### Community 169 - "EV warm start"
Cohesion: 0.22
Nodes (8): Build and run, Defaults and worker count, EV warm start, Experiment results (2026-12-10, sandbox, same seeds, same deals for every stream, 1,200 deals per point), PokerBench solver seed (6-handed), Purification at play time, Reading the numbers, Scoring noise

### Community 171 - "score_boxes"
Cohesion: 0.40
Nodes (4): _has(), replay_note(), score_boxes(), unpaired_rules()

### Community 173 - "Start here (every agent, every session)"
Cohesion: 0.25
Nodes (8): Current round: 6人-R3 (from 14 Dec 21:01 UTC), Keep this file current, Open, Rules (beyond AGENTS.md Safety), Start here (every agent, every session), Training speed (15 Dec), Training VM (Oracle, 2 cores, Ubuntu, UTC clock), Where things stand (15 Dec, ~12:00 Paris)

### Community 174 - "VM rollout: lookup-table rules bot, PyPy, DCFR (poker-exploit6)"
Cohesion: 0.25
Nodes (7): 1. Pull and note the speed before, 2. The 10-minute test (stops poker-exploit6 for about 13 minutes, then starts it again unchanged), 3. Switch the unit on (lookup table + DCFR, PyPy if step 2 installed it), 4. What success looks like (check 12 to 15 minutes after the restart, then after the hourly score), 5. Rollback (any problem: crash loop, memory, scores look broken), 6. Report to Jervis, VM rollout: lookup-table rules bot, PyPy, DCFR (poker-exploit6)

### Community 175 - "r6-milestone-issuer.yml"
Cohesion: 0.25
Nodes (7): concurrency, cancel-in-progress, group, jobs, name, permissions, contents

### Community 176 - "env"
Cohesion: 0.25
Nodes (8): R6_ACTUAL_APP_SLUG, R6_ACTUAL_INSTALLATION_ID, R6_EPHEMERAL_APP_TOKEN, R6_PRIVATE_ISSUER_KEY, R6_PRIVATE_PROOF_BUNDLE_B64, R6_PRIVATE_STOCK_SENDER_B64, R6_RUN_PERMIT, env

### Community 177 - "Repository update log"
Cohesion: 0.25
Nodes (8): 2026-12-19: First verified 6人-R6-V1 Rules+EV score, 2026-12-19: Same 1,000 Deals diagnostic, 2026-12-20: Independently verified R6 dashboard ingress (disabled by default), 2026-12-21: Plot the separate 10,000-deal R6 comparison, 2026-12-21: Protected manual issuer for the R6 training milestone, 2026-12-21: Separate R6 V2 10,000-deal comparison, 2026-12-22: Six-hour R6 scoring cycle (built, not installed), Repository update log

### Community 178 - "makeAbstraction"
Cohesion: 0.53
Nodes (5): makeAbstraction(), drawLevel(), ehs(), postflopBucket(), texture()

### Community 183 - "Mac: paired comparison of the 6-max exports (15 Dec 2026)"
Cohesion: 0.40
Nodes (4): 1. Copy (read only on the VM), 2. Run, 3. Report back, Mac: paired comparison of the 6-max exports (15 Dec 2026)

### Community 184 - "Protected one-time R6 milestone issuer"
Cohesion: 0.40
Nodes (4): Before approving either run, Owner-only inputs, Prepare, review, dispatch, Protected one-time R6 milestone issuer

### Community 185 - "VM rollout: hold promotion in poker-exploit6 (15 Dec 2026)"
Cohesion: 0.40
Nodes (4): Checks, Rollback, Steps (one ssh session to `ubuntu@<VM>`, key `~/.ssh/oracle_poker`), VM rollout: hold promotion in poker-exploit6 (15 Dec 2026)

### Community 186 - "Training together on two computers"
Cohesion: 0.40
Nodes (5): A round of collaboration, Notes, One-time setup (friend), Training together on two computers, Workers, memory, keeping the PC awake

### Community 187 - "Opponent pool, 10,000-deal scores, 3-max regulars and 7-seat scoring"
Cohesion: 0.40
Nodes (4): Comparability, Cost on the training VM (2 cores, trainers running), Opponent pool, 10,000-deal scores, 3-max regulars and 7-seat scoring, Why

### Community 188 - "html"
Cohesion: 0.18
Nodes (5): forward_benchmark_card(), forward_benchmark_plot(), hourly_chart(), replace_card(), replace_section()

### Community 191 - "Current poker handoff — 2026-12-22 (UTC)"
Cohesion: 0.67
Nodes (3): Current poker handoff — 2026-12-22 (UTC), What is ready and what remains open, What to start with

## Knowledge Gaps
- **6 isolated node(s):** `COTRAIN_REPO`, `PATH`, `holdem-cfr`, `kuhn-cfr`, `multiway-cfr` (+1 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1546 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **34 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Rulesets: trained bot vs the advisor's rules + EV model` connect `core.js` to `time`, `multiway_cfr/evaluate.py`?**
  _High betweenness centrality (0.210) - this node is a cross-community bridge._
- **Are the 121 inferred relationships involving `State` (e.g. with `Attacker` and `_fraction()`) actually correct?**
  _`State` has 121 INFERRED edges - model-reasoned connections that need verification._
- **What connects `COTRAIN_REPO`, `PATH`, `holdem-cfr` to the rest of the system?**
  _6 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `hand_spots.py` be split into smaller, more focused modules?**
  _Cohesion score 0.11904761904761904 - nodes in this community are weakly interconnected._
- **Why does `head_to_head_chunk()` connect `multiway_cfr/evaluate.py` to `.legal_actions`, `RulesBot`, `core.js`, `exploit.py`, `test_runs.py`, `State`, `json`?**
  _High betweenness centrality (0.129) - this node is a cross-community bridge._
- **Are the 113 inferred relationships involving `Config` (e.g. with `Compatibility and rollout` and `What we have (`multiway-cfr`)`) actually correct?**
  _`Config` has 113 INFERRED edges - model-reasoned connections that need verification._
- **Should `workflow.py` be split into smaller, more focused modules?**
  _Cohesion score 0.07069320521619767 - nodes in this community are weakly interconnected._