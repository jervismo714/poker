# Graph Report - coho  (2026-12-13)

## Corpus Check
- 247 files · ~226,910 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 6, .service 1, .timer 1)

## Summary
- 377 nodes · 730 edges · 18 communities (16 shown, 2 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 43 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `d450b87b`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- render.js
- tabs.test.js
- contributions
- OpponentProfiler
- html
- static_page
- analyzer.js
- score_card
- Analyzer
- range-view.test.js
- bot_table
- observations.test.js
- review.js
- run_card
- poker
- headline
- monitor.py
- AGENTS.md

## God Nodes (most connected - your core abstractions)
1. `Analyzer` - 26 edges
2. `htmlReport()` - 26 edges
3. `OpponentProfiler` - 24 edges
4. `render()` - 21 edges
5. `static_page()` - 13 edges
6. `run_card()` - 13 edges
7. `reviewSession()` - 11 edges
8. `rulesets_tab()` - 10 edges
9. `both()` - 10 edges
10. `machines_tab()` - 10 edges

## Surprising Connections (you probably didn't know these)
- `review()` --calls--> `reviewSession()`  [EXTRACTED]
  poker-advisor/tests/observations.test.js → poker-advisor/tools/session-review/review.js
- `foldedHand()` --calls--> `reviewSession()`  [EXTRACTED]
  poker-advisor/tests/session-review.test.js → poker-advisor/tools/session-review/review.js
- `main()` --calls--> `textSummary()`  [EXTRACTED]
  poker-advisor/tools/session-review/cli.js → poker-advisor/tools/session-review/render.js
- `main()` --calls--> `htmlReport()`  [EXTRACTED]
  poker-advisor/tools/session-review/cli.js → poker-advisor/tools/session-review/render.js
- `htmlReport()` --indirect_call--> `cumulative()`  [INFERRED]
  poker-advisor/tools/session-review/render.js → poker-advisor/tools/session-review/review.js

## Import Cycles
- None detected.

## Communities (18 total, 2 thin omitted)

### Community 0 - "render.js"
Cohesion: 0.08
Nodes (40): assert, c(), cards(), fakeFrame(), foldedHand(), fs, os, path (+32 more)

### Community 1 - "tabs.test.js"
Cohesion: 0.25
Nodes (5): assert, fs, PAGES, path, test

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

### Community 8 - "Analyzer"
Cohesion: 0.15
Nodes (5): Analyzer, checkSetting(), handKey(), scaleSeats(), toBigBlinds()

### Community 9 - "range-view.test.js"
Cohesion: 0.23
Nodes (4): assert, test, gridOf(), rangeView()

### Community 10 - "bot_table"
Cohesion: 0.20
Nodes (5): bot_table(), bots_section(), hands_words(), stat_cells(), strongest()

### Community 17 - "observations.test.js"
Cohesion: 0.06
Nodes (27): assert, cards(), cli(), deal, flop, fs, no, os (+19 more)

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
- **2 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Analyzer` connect `Analyzer` to `render.js`, `analyzer.js`?**
  _High betweenness centrality (0.074) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `htmlReport()` (e.g. with `render.js` and `aggregateOpp()`) actually correct?**
  _`htmlReport()` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Should `render.js` be split into smaller, more focused modules?**
  _Cohesion score 0.08069381598793364 - nodes in this community are weakly interconnected._
- **Why does `htmlReport()` connect `render.js` to `observations.test.js`, `review.js`?**
  _High betweenness centrality (0.024) - this node is a cross-community bridge._
- **Should `contributions` be split into smaller, more focused modules?**
  _Cohesion score 0.12681159420289856 - nodes in this community are weakly interconnected._
- **Should `OpponentProfiler` be split into smaller, more focused modules?**
  _Cohesion score 0.125 - nodes in this community are weakly interconnected._
- **Should `analyzer.js` be split into smaller, more focused modules?**
  _Cohesion score 0.0625 - nodes in this community are weakly interconnected._