# Run names: table-run-version

Every scored version of the exploit trainer is named `table-run-version`, for example `9人-R2-v3`: the
9-player table, its second training run, the third version of that run. The names are worked out by
`src/multiway_cfr/runs.py` and used in the trainer's `SCORE` log lines and on the dashboard.

## What a run is

A run is one stretch of training under the same settings. Each score now records `settings` in its history
entry:

| Setting | From |
|---|---|
| `players` | `--players` (or the champion's) |
| `base` | `--base` (bigger tables only) |
| `rules_share`, `tag_share`, `pool_share` | the training mix |
| `promote`, `league` | `--promote`, `--league` |
| `luck` | `--luck-samples` |
| `bet_sizes` | the champion's bet menu (`default`, `wide` or `custom`) |
| `score_deals`, `tag_deals`, `pool_deals` | how many deals each score uses |
| `champion` | a fingerprint of the `--champion` file |
| `rules_version` | `rules_bot.VERSION`, recorded at 3 players or fewer only (version 2, 12 Dec 2026: the advisor's blinds defend steals and an opener continues against a re-raise at those tables; 9-max play is unchanged) |

When a score's settings differ from the score before it, a new run starts and its versions count again from
v1. So restarting the trainer with other options always opens a new run, and only scores taken under the same
settings are drawn on the same line. The entry's `version` field (used for `field.pkl` and the league copies)
is unchanged; `run`, `run_version` and `label` are stored beside it for convenience.

## Old histories

Histories written before settings were recorded are mapped when they are read, never rewritten. Their scores
form one run until a measurement both scores record changes (the benchmark key `bench`, or the deal counts
`tag_hands` and `pool_hands`), which is how a restart with new settings shows in them. A history's first run
keeps its original numbers, starting at v0 (the untrained starting point); later runs count from v1.

| History | Names |
|---|---|
| shared self-play bot (pool v34, stopped) | `3人-共用-v34` |
| `exploit-history.json` (3 players, 11 Dec) | `3人-R1-v0` to `3人-R1-v9` |
| `exploit9-history.json` before 12 Dec 13:16 Paris | `9人-R1-v0` to `9人-R1-v13` (v13 was scored at 13:00 Paris, before the restart) |
| `exploit9-history.json` after the TAG-base restart | `9人-R2-…`; the next settings change opens `9人-R3` |
| `exploit3-tag-history.json` (3 players, TAG training) | `3人-R2-…` |

A history kept beside another one for the same table (`exploit.py --history`) starts its run numbers after
that one's; `RUN_OFFSET` in `runs.py` lists them. Add a line there when starting another side history.

## Dashboard

The dashboard shows one card per table for its newest run (from every history of that table, side histories
`exploitN-<name>-history.json` included), and folds every earlier run under 舊紀錄. Each card names the latest
version, when the run started and its main settings, and charts only that run's versions. The bot the trainer
currently plays against (the last promoted version) is marked 冠軍. See `docs/dashboard.md`.
