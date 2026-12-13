# Graph Report - coho  (2026-12-13)

## Corpus Check
- 245 files · ~224,781 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 6, .service 1, .timer 1)

## Summary
- 270 nodes · 535 edges · 9 communities
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 39 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `26fedc1c`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- render.js
- session-review.test.js
- observations.test.js
- review.js
- run_card
- poker
- headline
- monitor.py
- AGENTS.md

## God Nodes (most connected - your core abstractions)
1. `htmlReport()` - 26 edges
2. `render()` - 21 edges
3. `run_card()` - 13 edges
4. `static_page()` - 13 edges
5. `reviewSession()` - 11 edges
6. `both()` - 10 edges
7. `machines_tab()` - 10 edges
8. `rulesets_tab()` - 10 edges
9. `run_chart()` - 10 edges
10. `main()` - 9 edges

## Surprising Connections (you probably didn't know these)
- `foldedHand()` --calls--> `reviewSession()`  [EXTRACTED]
  poker-advisor/tests/session-review.test.js → poker-advisor/tools/session-review/review.js
- `main()` --calls--> `htmlReport()`  [EXTRACTED]
  poker-advisor/tools/session-review/cli.js → poker-advisor/tools/session-review/render.js
- `main()` --calls--> `textSummary()`  [EXTRACTED]
  poker-advisor/tools/session-review/cli.js → poker-advisor/tools/session-review/render.js
- `htmlReport()` --indirect_call--> `cumulative()`  [INFERRED]
  poker-advisor/tools/session-review/render.js → poker-advisor/tools/session-review/review.js
- `review()` --calls--> `reviewSession()`  [EXTRACTED]
  poker-advisor/tests/observations.test.js → poker-advisor/tools/session-review/review.js

## Import Cycles
- None detected.

## Communities (9 total, 0 thin omitted)

### Community 0 - "render.js"
Cohesion: 0.15
Nodes (31): aggregateOpp(), cardHtml(), cardsHtml(), chartSvg(), controls(), date(), esc(), filterRows() (+23 more)

### Community 1 - "session-review.test.js"
Cohesion: 0.09
Nodes (10): assert, c(), cards(), fakeFrame(), foldedHand(), fs, os, path (+2 more)

### Community 17 - "observations.test.js"
Cohesion: 0.06
Nodes (33): assert, cards(), cli(), deal, flop, fs, no, os (+25 more)

### Community 37 - "review.js"
Cohesion: 0.15
Nodes (21): blindOf(), category(), count(), {createHash}, events(), follows(), handClass(), heroAction() (+13 more)

### Community 67 - "run_card"
Cohesion: 0.06
Nodes (22): bot_table(), bots_section(), collect_runs(), computer_tiles(), hands_words(), _has(), old_run(), per_hour() (+14 more)

### Community 89 - "poker"
Cohesion: 0.33
Nodes (4): poker, Projects, Quick start, Working on this together

### Community 94 - "headline"
Cohesion: 0.25
Nodes (7): _clear_win(), headline(), judge(), margin(), replace_checks(), score_box(), whole()

### Community 100 - "monitor.py"
Cohesion: 0.06
Nodes (31): ago(), both(), chart(), contributions(), work(), duration(), fetch_static(), hourly_chart() (+23 more)

### Community 103 - "AGENTS.md"
Cohesion: 0.22
Nodes (7): Code graph, Git, Precedence, Roles and models, Safety (no lower file may loosen these), Tests, Toolchain

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `htmlReport()` connect `render.js` to `observations.test.js`, `session-review.test.js`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `htmlReport()` (e.g. with `render.js` and `aggregateOpp()`) actually correct?**
  _`htmlReport()` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Should `session-review.test.js` be split into smaller, more focused modules?**
  _Cohesion score 0.08923076923076922 - nodes in this community are weakly interconnected._
- **Why does `reviewSession()` connect `observations.test.js` to `session-review.test.js`, `review.js`?**
  _High betweenness centrality (0.011) - this node is a cross-community bridge._
- **Should `observations.test.js` be split into smaller, more focused modules?**
  _Cohesion score 0.05660377358490566 - nodes in this community are weakly interconnected._
- **Why does `run_chart()` connect `run_card` to `monitor.py`?**
  _High betweenness centrality (0.010) - this node is a cross-community bridge._
- **Should `review.js` be split into smaller, more focused modules?**
  _Cohesion score 0.1452991452991453 - nodes in this community are weakly interconnected._