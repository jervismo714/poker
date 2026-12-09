# Co-training: two computers, one bot

Everyone trains the same shared bot for a while, then uploads what they learned. The uploads are
combined into a new shared version, and the next round starts from that. The files travel through
GitHub (as "release" files, so they do not clutter the code), so nobody needs a shared drive.

You need: **Python 3.10 or newer**, **git**, and a GitHub login that can access this repository
(Jervis invites collaborators under Settings > Collaborators). No `pip install` is needed.

## Your everyday command

```
git clone https://github.com/jervismo714/poker
cd poker/multiway-cfr
python cotrain.py
```
That downloads the latest shared bot, trains for 2 hours (`python cotrain.py --minutes 60` for a different length),
uploads the result and, if the computer has enough memory, merges. The first run may open a
browser or ask you to log in to GitHub. Leave the computer plugged in; it is kept awake while it runs.
If you stop it with Ctrl+C, run the same command again and it continues.

Other commands: `python cotrain.py status` (versions and who contributed how much),
`python cotrain.py merge`, `python cotrain.py strategy` (download the playable bot).

## Jervis (Mac)
- First time only, to start the shared bot from the current training:
  `python3 cotrain.py init runs/blueprint3.ckpt`
- When the overnight run has finished: `python3 cotrain.py submit runs/blueprint3.ckpt`
  (adds that night's work), then `python3 cotrain.py` as usual.
- macOS's built-in `python3` may be too old; `brew install python@3.12` if `python3 --version`
  shows less than 3.10.

## Friend (Windows)
1. Install Python from python.org (tick "Add python.exe to PATH") and Git from git-scm.com.
2. In PowerShell run the three commands above, with `python cotrain.py`.

Native Windows uses **one** processor core, because the trainer needs a Linux feature. For all
cores, use WSL2 instead (a Linux inside Windows, see `../COLLABORATE.md`) and run the same
commands there. If git cannot log in inside WSL, set the `GITHUB_TOKEN` variable (the message tells how).

## Memory
Training needs roughly 3.5 GB of free memory per million learned situations (about 9 GB now, and
it grows). The command checks first and says so if the computer is too small. Merging needs about
2.5 GB per million (a GitHub Action runner has 16 GB on a public repository, so it stops fitting at
roughly 5 million situations; the job then fails with a message and a bigger computer must run `merge`).
Small computers skip the automatic merge.

## Merging
Contributions wait on GitHub until merged. Any of these does it:
- the end of `python cotrain.py` on a computer with enough memory,
- `python cotrain.py merge` by hand,
- the GitHub Action `cotrain-merge` (every 3 hours, or "Run workflow" in the Actions tab).

Work trained on an older shared version is still added to the newest one. Merging refuses
(and says why) if the game rules or card grouping differ between computers, so keep everyone on
the same code version (`git pull`). A contribution that cannot be merged is renamed `rejected-...`
or `orphan-...` (visible in `status`) so it never blocks the others; `merge --dry-run` shows the plan
without changing anything.

## How it works (for reviewers)
Files are assets of the GitHub release tagged `cotrain-data`: `base-vNNNN.ckpt.xz` (shared state,
about 50 MB), `contrib-vNNNN-<who>-<time>.ckpt.xz` (one per round) and a small `.json` next to each.
Training is the existing `multiway_cfr.train` run from the downloaded base; merging reuses
`multiway_cfr.merge` (`base + sum of each contribution's change`, with its safeguards). The two newest
bases are kept so a late contribution can be rebased. The files are public if the repository is.
Contribution files carry a random id (kept in `.cotrain/id`) rather than your name; `--name` sets a label.
Checkpoints are read with an unpickler that refuses to load any code, and downloads are checked
against GitHub's SHA-256.
Releases were chosen over git history (a 50 MB file per round would bloat the repo) and Git LFS
(small free quota).

## Training dashboard on the web
The **Machines** tab shows, per machine (the `--name` it contributes under, or its random id): batches, iterations,
CPU-hours (workers × training time), last submission, an hourly iterations chart and the latest batches. It reads the
release's info files, and each merge keeps a `ledger` in the shared version's info file because merged contributions are
deleted. Use `--name mac` / `--name oracle` to get readable labels (or map ids in `runs/machines.json`). Older
contributions have no timing, so they show "–" for CPU-hours. Only the kind of computer ("Linux aarch64, 4 cores") is
uploaded, never its hostname.
`scripts/monitor.py` writes `runs/dashboard.html` (hover over any point to see its value).
`python cotrain.py dashboard --every 60` copies that page into the repository as
`multiway-cfr/dashboard/index.html`, where GitHub Pages already serves it:
https://jervismo714.github.io/poker/multiway-cfr/dashboard/ . Each publish is one small normal commit
to `main` (no force-push, no other file touched), which is why an hour or more between publishes is
recommended (about 24 commits a day at hourly). Because `main` moves, run `git pull --rebase` before you push your own work. It is view-only. If `main` becomes protected the command says so.

## Champion: keep the version with the best measured EV
`python cotrain.py champion --every 30` (beside the trainer, one computer) scores each new shared version at 4 rule-based tables
(2 TAG, TAG + maniac, 2 stations, 2 maniacs; 2,000 deals each, every seat rotated) and head-to-head against the current champion
(1 copy against 2). A version replaces the champion only if it leads head-to-head by more than 2 standard errors (about 30 bb/100 at 2,000 deals) and its field EV (inverse-variance weighted, so noisy station tables count less) is not more than one standard
error below the champion's. Head-to-head is self-play and can be non-transitive, and the field is rule-based bots, not an equilibrium-like opponent such as Slumbot; treat the champion as the best of what was measured, not proven strongest. The scorer runs at nice 19 with the highest OOM score, so a memory squeeze kills it, not the trainer. Files in `<workdir>/champion/`: `champion.pkl` (playable strategy), `champion.json`, `history.jsonl`.
Training itself still minimises regret, so this is the selector, not a new objective; a true best response is not computed (3 players).

## Strength and host stats on the hosted dashboard
On a training computer (e.g. the Oracle VM) run `python cotrain.py stats --every 5` beside the trainer
(nice 19, so training comes first; Linux, macOS and Windows with `psutil` installed; run it on one computer only, since two would mix their samples). Each tick uploads `stats.json` to the `cotrain-data` release: CPU, memory,
swap, uptime, the shared version and situation count, and the strength of each new shared version against the
fixed `evaluate.py` tables (`--hands`, default 1000 per table, once per version). The `dashboard` workflow reads it
every 30 minutes and the page is republished at least hourly. The Overview tab shows it; the raw copy is `dashboard/stats.json`.

### Benchmark opponents and the strength index
Each new shared version is scored at three kinds of table, each as bb/100 with a standard error:
- **Rule-based bots** (2 TAG, 2 stations, 2 random).
- **Itself, older:** 2 copies of the **anchor** (a fixed older version; chosen once, kept in `<workdir>/stats/anchor-strategy.pkl`, preferably the oldest shared version still on the release, otherwise the first version scored) and 2 copies of the **previous** scored version. Delete the anchor files only to re-anchor on purpose: index history is not comparable across anchors.
- **Slumbot (heads-up only, so it measures the heads-up Hold'em bot, not this 3-player bot).** Run `holdem-cfr/scripts/benchmark_slumbot.sh STRATEGY.pkl [HANDS]` on a computer that can reach slumbot.com (e.g. the Mac, from cron/launchd). It uploads `slumbot.json` to the release; the publisher copies the newest one into `stats.json` with its timestamp, so the dashboard shows the result and its age while that computer is off. Slumbot results are noisy (about ±50 bb/100 per 1,000 hands): read the error bar.

The 0-100 **strength index** (3-player) is `0.4 × vs-TAG + 0.6 × vs-anchor`: -150 / +150 bb/100 against 2 TAG score 0 / 100; -40 / 0 / +40 against the anchor score 0 / 50 / 100 (50 counted until an anchor result exists). Slumbot has its own heads-up scale, -150 to +10 bb/100, and is never mixed in. The maps live in `src/multiway_cfr/cotrain/strength_index.py`.

Re-anchor on purpose (delete `anchor.pkl` and `anchor.json` in the stats workdir) once the bot beats the anchor by about +30 bb/100:
past +40 the anchor part of the index pins at 100 again. History points record which anchor they used, and the page ignores
anchor results from a different anchor.
