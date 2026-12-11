# Project handoff

Read this first if you are picking the project up cold (a person or a fresh Claude session). It is a snapshot from 2026-12-11; check `git log` and open PRs for anything newer. Per-task handoffs are a different thing: those use `docs/HANDOFF.template.md`.

## Goal

A poker AI built with counterfactual regret minimization (CFR), from a toy game up to multiway No-Limit Hold'em, plus a practical advisor for live practice play. The bots are for study and benchmarking only. **Never connect any bot to real-money or club sites** (see `AGENTS.md` Safety).

Owner: Jervis (`jervismo714`), sole active author. A friend is invited as a collaborator but is not active.

## Subprojects

| Folder | What | Status |
|---|---|---|
| `kuhn-cfr/` | Vanilla CFR on Kuhn poker, exact exploitability, browser demo | Done |
| `holdem-cfr/` | Heads-up NLHE external-sampling MCCFR, Slumbot client | v1 -119 bb/100, v2 -62 bb/100 vs Slumbot. Remaining leaks: weak postflop jams, loose calls of shoves |
| `multiway-cfr/` | 3-max MCCFR bot (trainer, bots, evaluation, checkpoint merge), scaling toward 6-max | Training ongoing, see below. v9 exploit bot (trained against the rules+EV model) scores **+143 ± 27 bb/100** at 3-max vs rules+EV; 9-max hybrid scorer (#102) |
| `poker-advisor/` | Full-table advisor (up to ~10 seats): preflop charts, Monte Carlo equity vs ranges, pot odds, the trained 3-handed bot, screenshot scanner, and a Mac "mirror" helper that reads a mirrored phone screen | Usable and actively developed |
| `dashboard/` | Static training/strength dashboard, rebuilt by CI | Live |

Each folder has its own `README.md` and `AGENTS.md`/`CLAUDE.md`; read the nearest one before editing.

## Running infrastructure

- **Training VM.** An Oracle Cloud ARM VM (`poker-train`, Ubuntu, 2 OCPU / 12 GB) trains 24/7 and auto-restarts on crash or reboot. It contributes to the shared "cotrain" pool. The address and SSH key are not recorded here because this repo is public; ask Jervis (key lives at `~/.ssh/oracle_poker` on their Mac, user `ubuntu`).
- **Shared pool.** Checkpoints are merged through the `cotrain-data` GitHub release (`.github/workflows/cotrain-merge.yml`, `multiway-cfr/COLLABORATE.md`). Merge loads only through `multiway_cfr.safe_pickle`. Capacity is capped by VM RAM until the merge-step rewrite after compact storage (#39) lands; practical ceiling is a few million situations.
- **Dashboard:** https://jervismo714.github.io/poker/dashboard/ (workflow `dashboard.yml`).
- **Advisor:** https://jervismo714.github.io/poker/poker-advisor/ (GitHub Pages serves `poker-advisor/dist/index.html`).
- **Blueprint sync.** `advisor-blueprint.yml` exports the shared pool to `poker-advisor/dist/blueprint.mwb.gz` every 2 h, and only commits when the pool grew 10%. GitHub's cron is unreliable on this repo, so schedules slip. The proper fix is a cron on the training VM that triggers the workflow (`workflow_dispatch`).
- **Mac helper.** The mirror advisor runs on Jervis's Mac and needs Screen Recording permission. Launcher: `bash poker-advisor/tools/mirror-advisor/launcher/install.sh --app` (drops an app on the Desktop). Manual run: `npm run mirror-advisor -- --open` from `poker-advisor/`; it serves a page on `127.0.0.1:8765`.
- **Oracle services were stopped for ~9 h on 2026-12-11** (champion runner, rulesets scorer, trainer). A Mac Remote Control session was restarting them; check that they are back before trusting dashboard numbers.
- The Mac is not needed for training any more (its 10 h run finished).
- Slumbot (slumbot.com) is unreachable from cloud sandboxes; run Slumbot benchmarks locally.

## Common commands

```bash
# Advisor (from poker-advisor/)
node --test tests/*.test.js
python3 build.py                      # writes dist/index.html

# Python projects
cd multiway-cfr && pip install -e ".[dev]" && python -m pytest

# Export a blueprint for the advisor
python -m multiway_cfr.export <snapshot.pkl[.xz]> poker-advisor/dist/blueprint.mwb.gz
```

Blueprints and checkpoints carry an abstraction fingerprint (`abstraction.signature()`); export, merge and the advisor refuse a mismatch. Do not bypass it. Only `poker-advisor/dist/blueprint.mwb.gz` may be committed as a trained artifact.

## How the work is organised

- Jervis talks to a **coordinator** Claude (Opus 4.7), which starts **coding threads** (Sonnet 5.5) and then **review threads** (Opus 5.5) on the finished code. Planner is Opus 5.5, tester Haiku 5.5 (see `AGENTS.md`).
- Everything goes through PRs against `main`; never force-push.
- **Standing rule:** once the Opus review clears (no blockers) and the branch is mergeable, the PR is merged without asking. Ask only when in doubt.
- Questions to Jervis: one plain-English sentence, prefixed `for jervis:`, with a default chosen where possible.
- Prefers free local training over paid cloud, and clean typed Python, not tutorial style.
- Review write-ups and probe scripts from past PRs are in the project's shared files, not in this repo.

## Advisor in brief

- Logic in `poker-advisor/src/core.js`; trained 3-handed bot in `src/trained.js` (reads the blueprint, pins the abstraction signature); UI in `src/index.template.html`.
- Screenshot scanner (`SCANNER.md`, `src/`) reads cards, pot, stacks and seats from a screenshot. Tap-to-change cards, a 52-card picker, opponent seat actions, raise-size ladder and EV display are in the UI.
- Mirror helper (`tools/mirror-advisor/`): lists windows, captures the mirrored phone, runs the same scanner, pushes advice to a local page and a Mac overlay. It also tracks live opponent actions and reads the dealer button.
- **Hybrid main panel (#101):** the left panel is the hybrid (trained bot, with the rules+EV model as fallback where the bot is outside its abstraction or unsure); the right panel is plain rules+EV. Same on the web page and the mirror.
- Opponent ranges are rule-of-thumb; the trained bot covers 3-handed 100 bb only, so at bigger tables the hybrid falls back to rules+EV (see 9-max hybrid below).

## Recent PRs worth knowing

- #39 compact infoset storage (memory ceiling work)
- #41 dealer button, card faces, interactive buttons in the mirror UI
- #42 EV reconciliation
- #43 scanner speed and diagnostics
- #45 scanner v2 (card badge, turn, checks)
- #46 raise-size ladder
- #47 hero all-in and badge-covered cards
- #48 short-stack EV override
- #93, #94 train against the rules+EV model (exploit vs rules)
- #95 lint cleanup; #97 hole-card flame fix
- #99 mirror reads VPIP badges; #100 live equity card
- #101 hybrid advisor panel; #102 9-max hybrid and scorer

## Bot strength (2026-12-11)

- Goal: a bot that beats rules+EV by a lot and plays like a pro.
- **v9 exploit bot**, trained as a best response against the rules+EV model (#93, #94): +143 ± 27 bb/100 vs rules+EV at 3-max.
- **9-max hybrid** (#102): v9 plays when it is folded to the button, rules+EV plays everywhere else. Scores +14.3 ± 2.3 bb/100 at 9 seats, measured with the new 9-seat scorer. Jervis approved training at 9 seats directly (design: `research/9max-design-1211.md` in the shared files).
- Jervis approved publishing v9 to the public GitHub release.
- Earlier Slumbot numbers (heads-up, `holdem-cfr/`) are in the table above.

## Open gaps

- **PR #98 (false pot-mismatch banner) is open**, waiting for Jervis's merge word.
- **Dashboard strength tile is stale:** it still shows the old v13 at -17 bb/100; the publisher needs to point at v9 (fix queued).
- Jervis's stated next step: simplify the codebase, review it and cut useless lines (not started; do it as a reviewed PR, not overnight).

- **Chips-mode ClubGG tables are not converted to BB.** The overlay asks the user to switch the table to BB display. Probably the biggest cause of blank advice.
- **Limpers are undetected** (1 BB chips preflop read as blinds). A pot-vs-chips guard (gap > 2.5 BB) covers missed raises only.
- Hero at 0 BB (all-in) shows "waiting for showdown".
- Time bar, check inference and all-in label logic are tested only on static or synthetic frames; no real "hero just acted" or fold frame yet. Jervis's screenshots arrive as ~640 px phone photos, too small for the reader; ask for `--save-frames` captures to use as fixtures.
- The mirror helper has had only limited real-Mac testing (JXA window listing, `screencapture`, AirPlay window owner, permission behaviour).
- A single hole-card misread can reset the tracked hand; fix is a 2-frame debounce.
- Shared pool capacity is capped until the merge-step rewrite lands.
- Dashboard and blueprint refresh depend on GitHub cron; move to a cron on the VM.
- Bot strength: remaining leaks are weak postflop jams and loose calls of shoves; research items (off-tree bet mapping, zero rare actions, Pluribus-style pruning) are being built.

## Where to look next

1. `README.md`, then the README of the folder you touch.
2. `multiway-cfr/COLLABORATE.md` for multi-machine training.
3. `poker-advisor/SCANNER.md` for scanner fixtures and thresholds.
4. Open PRs and `git log --oneline | head -30` for what is in flight.
