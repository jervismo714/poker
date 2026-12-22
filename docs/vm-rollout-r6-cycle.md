STATUS: NOT READY

# VM rollout: R6 score every six hours

Not installed. Never reboot the VM. Never stop, restart, signal or lock `poker-r6a-fresh`. Stop and report if a check fails.

## Before anything (all must be true)

1. The R6 backup on the Mac is confirmed complete.
2. Jervis approves installing this, including publishing the aggregate scores. (The kit's `AUTHORIZED` scope says
   "private scoring"; it does not by itself approve publication.)
3. The owner files below exist. The script refuses with `not-authorized` without them. Do not invent them.

`B=/home/ubuntu/poker-score/owner-r6-scoring-pilot-v4-once/bundle`. All paths inside `profile.json` are relative
to `B` unless absolute. A file reference is `{"path": ..., "sha256": ...}`.

### `$B/r6-auto-score-v1/profile.json` (owner-only; written by Jervis, or by Claude only after Jervis says so)

Exactly these 16 keys (`tick.pin_table`):

| key | value |
|---|---|
| `schema` | `r6-auto-score-host-v1` |
| `workflow` | sha256 of `tick.py`, `bridge.py`, `intake_coordinator.py`, `fresh_pool.py`, `policy_fingerprint.py` |
| `worker` | reference to `r6-auto-score-worker-v1/score_worker.py` |
| `score_verifier` | reference to `r6-auto-score-worker-v1/verify_score.py` |
| `freshness_source` | reference to `r6-auto-score-v1/fresh_pool.py` |
| `install_policy` | reference to the marker file below |
| `adapter` | reference to `r6-auto-score-v1/r6-native-adapter.json` |
| `evaluation` | reference to a file with the content of `r6-stock-evaluator-production.example.json` (the one with `decision_fingerprint_source_sha256`) |
| `runtime` | `{"implementation","python":[3,10,x],"node","node_binary_sha256","jobs":1,"wall_seconds":5000}` as the VM reports them |
| `assets` | references `engine`, `base`, `field_v23` (the hashes are fixed in `score_worker.py`) |
| `historical` | at least one `{label: reference}`: files of `[seed, fingerprint]` pairs from earlier scored cohorts. Jervis chooses them |
| `trainer` | `/home/ubuntu/r6-trainer/state/r6a-fresh-v1` |
| `v0_path` | the v0 field pickle (hash `V0` in `score_worker.py`) |
| `epoch_floor` | integer >= 643300 |
| `min_free_bytes` | >= 2147483648 (the cycle itself also stops below 5 GB) |
| `spool_cap_bytes` | 1 to 8 GiB (required by the kit; the cycle uses its own retention) |

### Marker (`install_policy`, written by Jervis: it is the scoring approval)

`{"schema":"r6-stock-score-install-policy-v1","worker_sha256":<score_worker.py>,"freshness_verifier_sha256":<fresh_pool.py>,"scope":"private original export + paired Rules score only","approved":true}`

### `$B/r6-auto-score-v1/AUTHORIZED` (written by Jervis)

`{"schema":"r6-score-local-install-v1","scope":"automatic private scoring; no promotion, no deployment","profile_sha256":<profile.json>,"approved":true}`

### Staged kit assets (as `ops/vm-pilot.sh` stages them)

`poker-pair-v25-v1/{base,field}.pkl`, the learner tar.gz, `r6-exact-model-recovery-v1/anchor.native.pkl`, and the empty
`r6-league-mix-queue-v1/exclusive-run-roster-v2/lock`.

## Time budget: not yet shown to fit

The kit allows at most 5000 s per scorer run. The kit's own speed canary (35% CPU) did 500 deals in 525 s and
recorded `forecast_did_not_fit`. Scaling its CPU time to 10,000 deals at 75% gives roughly 4300 s. That is an
estimate, not a measurement. The manual full run below decides it. If it does not finish, keep the timer off.

## Steps (after the above)

```sh
B=/home/ubuntu/poker-score/owner-r6-scoring-pilot-v4-once/bundle
git -C ~/poker-publish log -1 --oneline        # must contain this change (merged to main)
install -d -m 700 ~/r6-cycle ~/r6-cycle/bin ~/r6-cycle/public $B/r6-cycle-private
install -m 755 ~/poker-publish/multiway-cfr/scripts/r6_cycle.py ~/r6-cycle/bin/
cat ~/r6-trainer/state/r6a-fresh-v1/status.json > ~/r6-cycle/pace-before.json; date
sudo cp ~/poker-publish/deploy/r6-cycle/r6-cycle{.service,.timer,-verify.service} /etc/systemd/system/
sudo systemctl daemon-reload
time sudo systemctl start r6-cycle.service     # one manual full run; the timer stays off
```

## Success checks

1. `journalctl -u r6-cycle -n 30` ends `cycle: ok`; record the wall time and the unit's peak memory.
2. `~/r6-cycle/public/r6-cycle-scores.json` has one row; `$B/r6-cycle-private/jobs/*/row.json` exists.
3. Trainer pace: `systemctl is-active poker-r6a-fresh` is `active`, same `MainPID`, and traversals per hour during the
   run (from `status.json`) against the hour before. Report the number; Jervis decides if the slowdown is acceptable.
4. After the next publish (10 min): `journalctl -u r6-cycle-verify` says `main=True page=True`.
5. Only then: `sudo systemctl enable --now r6-cycle.timer`.

## Rollback

```sh
sudo systemctl disable --now r6-cycle.timer
sudo systemctl stop r6-cycle.service r6-cycle-verify.service
sudo rm /etc/systemd/system/r6-cycle{.service,.timer,-verify.service} && sudo systemctl daemon-reload
```

The trainer is untouched. Keep `r6-cycle-private` and `~/r6-cycle` (the receipts). To hide the card, remove
`dashboard/r6-cycle-scores.json` from main after the units are off.
