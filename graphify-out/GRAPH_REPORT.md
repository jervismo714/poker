# Graph Report - coho  (2026-12-13)

## Corpus Check
- 245 files · ~222,512 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 6, .service 1, .timer 1)

## Summary
- 186 nodes · 332 edges · 9 communities (8 shown, 1 thin omitted)
- Extraction: 97% EXTRACTED · 3% INFERRED · 0% AMBIGUOUS · INFERRED: 10 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `47099312`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- ref_node_assert
- recorder.js
- html
- run_card
- poker
- monitor.py
- render
- AGENTS.md
- score_card

## God Nodes (most connected - your core abstractions)
1. `render()` - 21 edges
2. `run_card()` - 13 edges
3. `static_page()` - 13 edges
4. `both()` - 10 edges
5. `machines_tab()` - 10 edges
6. `rulesets_tab()` - 10 edges
7. `run_chart()` - 10 edges
8. `HandRecorder` - 10 edges
9. `contributions()` - 9 edges
10. `zh_when()` - 9 edges

## Surprising Connections (you probably didn't know these)
- `render()` --calls--> `duration()`  [EXTRACTED]
  multiway-cfr/scripts/monitor.py → multiway-cfr/scripts/monitor.py  _Bridges community 58 → community 100_
- `score_card()` --calls--> `both()`  [EXTRACTED]
  multiway-cfr/scripts/monitor.py → multiway-cfr/scripts/monitor.py  _Bridges community 58 → community 120_
- `render()` --calls--> `score_card()`  [EXTRACTED]
  multiway-cfr/scripts/monitor.py → multiway-cfr/scripts/monitor.py  _Bridges community 120 → community 100_
- `static_page()` --calls--> `machines_tab()`  [EXTRACTED]
  multiway-cfr/scripts/monitor.py → multiway-cfr/scripts/monitor.py  _Bridges community 58 → community 67_
- `bot_table()` --calls--> `zh_when()`  [EXTRACTED]
  multiway-cfr/scripts/monitor.py → multiway-cfr/scripts/monitor.py  _Bridges community 67 → community 94_

## Import Cycles
- None detected.

## Communities (9 total, 1 thin omitted)

### Community 17 - "ref_node_assert"
Cohesion: 0.10
Nodes (13): assert, chrome, {execSync}, fs, path, playwright, SCREENSHOT, test (+5 more)

### Community 37 - "recorder.js"
Cohesion: 0.11
Nodes (18): attachRecorder(), crypto, digest(), fresh(), fs, full(), HandRecorder, keyOf() (+10 more)

### Community 58 - "html"
Cohesion: 0.11
Nodes (16): ago(), both(), chart(), duration(), hourly_chart(), hours(), local(), machines_tab() (+8 more)

### Community 67 - "run_card"
Cohesion: 0.09
Nodes (14): bots_section(), collect_runs(), computer_tiles(), old_run(), per_hour(), rate_words(), reference_chart(), run_card() (+6 more)

### Community 89 - "poker"
Cohesion: 0.33
Nodes (4): poker, Projects, Quick start, Working on this together

### Community 94 - "monitor.py"
Cohesion: 0.11
Nodes (15): bot_table(), _clear_win(), hands_words(), _has(), headline(), judge(), margin(), replace_card() (+7 more)

### Community 100 - "render"
Cohesion: 0.11
Nodes (13): contributions(), work(), fetch_static(), live_run(), main(), memory_gb(), read(), _refresh_ledger() (+5 more)

### Community 103 - "AGENTS.md"
Cohesion: 0.22
Nodes (7): Code graph, Git, Precedence, Roles and models, Safety (no lower file may loosen these), Tests, Toolchain

## Knowledge Gaps
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `run_chart()` connect `run_card` to `html`, `monitor.py`?**
  _High betweenness centrality (0.020) - this node is a cross-community bridge._
- **Should `ref_node_assert` be split into smaller, more focused modules?**
  _Cohesion score 0.09881422924901186 - nodes in this community are weakly interconnected._
- **Why does `strength()` connect `html` to `render`, `monitor.py`?**
  _High betweenness centrality (0.017) - this node is a cross-community bridge._
- **Should `recorder.js` be split into smaller, more focused modules?**
  _Cohesion score 0.10887096774193548 - nodes in this community are weakly interconnected._
- **Why does `render_static()` connect `render` to `run_card`, `monitor.py`?**
  _High betweenness centrality (0.014) - this node is a cross-community bridge._
- **Should `html` be split into smaller, more focused modules?**
  _Cohesion score 0.10666666666666667 - nodes in this community are weakly interconnected._
- **Should `run_card` be split into smaller, more focused modules?**
  _Cohesion score 0.09113300492610837 - nodes in this community are weakly interconnected._