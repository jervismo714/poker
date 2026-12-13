# Graph Report - coho  (2026-12-13)

## Corpus Check
- 249 files · ~229,788 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 6, .service 1, .timer 1)

## Summary
- 440 nodes · 855 edges · 19 communities (18 shown, 1 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 55 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `b8ace85d`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- render.js
- session-review-ui.test.js
- contributions
- OpponentProfiler
- html
- static_page
- analyzer.js
- score_card
- Analyzer
- recorder.js
- bot_table
- Opponents, offline
- observations.test.js
- review.js
- run_card
- poker
- headline
- monitor.py
- AGENTS.md

## God Nodes (most connected - your core abstractions)
1. `htmlReport()` - 29 edges
2. `Analyzer` - 26 edges
3. `OpponentProfiler` - 24 edges
4. `render()` - 21 edges
5. `HandRecorder` - 14 edges
6. `static_page()` - 13 edges
7. `run_card()` - 13 edges
8. `reviewSession()` - 12 edges
9. `textSummary()` - 10 edges
10. `main()` - 10 edges

## Surprising Connections (you probably didn't know these)
- `foldedHand()` --calls--> `reviewSession()`  [EXTRACTED]
  poker-advisor/tests/session-review.test.js → poker-advisor/tools/session-review/review.js
- `main()` --calls--> `textSummary()`  [EXTRACTED]
  poker-advisor/tools/session-review/cli.js → poker-advisor/tools/session-review/render.js
- `main()` --calls--> `htmlReport()`  [EXTRACTED]
  poker-advisor/tools/session-review/cli.js → poker-advisor/tools/session-review/render.js
- `htmlReport()` --indirect_call--> `cumulative()`  [INFERRED]
  poker-advisor/tools/session-review/render.js → poker-advisor/tools/session-review/review.js
- `htmlReport()` --calls--> `groupRows()`  [EXTRACTED]
  poker-advisor/tools/session-review/render.js → poker-advisor/tools/session-review/review.js

## Import Cycles
- None detected.

## Communities (19 total, 1 thin omitted)

### Community 0 - "render.js"
Cohesion: 0.09
Nodes (42): assert, c(), cards(), fakeFrame(), foldedHand(), fs, os, path (+34 more)

### Community 1 - "session-review-ui.test.js"
Cohesion: 0.06
Nodes (23): assert, chrome, {execSync}, fs, path, playwright, STATE, test (+15 more)

### Community 2 - "contributions"
Cohesion: 0.13
Nodes (11): contributions(), work(), fetch_static(), live_run(), main(), read(), _refresh_ledger(), render() (+3 more)

### Community 3 - "OpponentProfiler"
Cohesion: 0.12
Nodes (7): emptySeat(), markFacedRaise(), OpponentProfiler, showdownEntry(), showdownSummary(), streetOf(), STREETS

### Community 4 - "html"
Cohesion: 0.17
Nodes (9): both(), hourly_chart(), hours(), local(), machines_tab(), rows_chart(), status_of(), strength() (+1 more)

### Community 5 - "static_page"
Cohesion: 0.29
Nodes (4): collect_runs(), replace_card(), replace_section(), static_page()

### Community 6 - "analyzer.js"
Cohesion: 0.06
Nodes (4): CHOICES, WAITING, gridOf(), rangeView()

### Community 8 - "Analyzer"
Cohesion: 0.15
Nodes (5): Analyzer, checkSetting(), handKey(), scaleSeats(), toBigBlinds()

### Community 9 - "recorder.js"
Cohesion: 0.11
Nodes (21): cards(), record(), record(), attachRecorder(), crypto, digest(), fresh(), fs (+13 more)

### Community 10 - "bot_table"
Cohesion: 0.20
Nodes (5): bot_table(), bots_section(), hands_words(), stat_cells(), strongest()

### Community 11 - "Opponents, offline"
Cohesion: 0.25
Nodes (7): Local data, Manual verification, Opponents, offline, Results report, Session review, What it cannot tell (shown as such, never guessed), What the report shows

### Community 17 - "observations.test.js"
Cohesion: 0.06
Nodes (28): assert, cli(), deal, flop, fs, no, noManualInStats(), os (+20 more)

### Community 37 - "review.js"
Cohesion: 0.14
Nodes (28): correction(), blindOf(), category(), count(), {createHash}, events(), follows(), groupRows() (+20 more)

### Community 67 - "run_card"
Cohesion: 0.11
Nodes (13): computer_tiles(), _has(), old_run(), per_hour(), rate_words(), reference_chart(), run_card(), run_chart() (+5 more)

### Community 89 - "poker"
Cohesion: 0.33
Nodes (4): poker, Projects, Quick start, Working on this together

### Community 94 - "headline"
Cohesion: 0.25
Nodes (7): _clear_win(), headline(), judge(), margin(), replace_checks(), score_box(), whole()

### Community 100 - "monitor.py"
Cohesion: 0.15
Nodes (9): ago(), chart(), duration(), memory_gb(), pct(), rulesets_tab(), sh(), signed() (+1 more)

### Community 103 - "AGENTS.md"
Cohesion: 0.22
Nodes (7): Code graph, Git, Precedence, Roles and models, Safety (no lower file may loosen these), Tests, Toolchain

## Knowledge Gaps
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Analyzer` connect `Analyzer` to `render.js`, `analyzer.js`?**
  _High betweenness centrality (0.068) - this node is a cross-community bridge._
- **Are the 14 inferred relationships involving `htmlReport()` (e.g. with `render.js` and `aggregateOpp()`) actually correct?**
  _`htmlReport()` has 14 INFERRED edges - model-reasoned connections that need verification._
- **Should `render.js` be split into smaller, more focused modules?**
  _Cohesion score 0.08597285067873303 - nodes in this community are weakly interconnected._
- **Why does `htmlReport()` connect `render.js` to `observations.test.js`, `review.js`, `session-review-ui.test.js`?**
  _High betweenness centrality (0.024) - this node is a cross-community bridge._
- **Should `session-review-ui.test.js` be split into smaller, more focused modules?**
  _Cohesion score 0.05853658536585366 - nodes in this community are weakly interconnected._
- **Should `contributions` be split into smaller, more focused modules?**
  _Cohesion score 0.12681159420289856 - nodes in this community are weakly interconnected._
- **Should `OpponentProfiler` be split into smaller, more focused modules?**
  _Cohesion score 0.125 - nodes in this community are weakly interconnected._