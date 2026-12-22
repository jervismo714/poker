STATUS: DONE (installed 22 Dec 2026, timer on)

# VM rollout: R6 score every six hours

Never reboot the VM. Never stop, restart, signal or lock `poker-r6a-fresh`. Stop and report if a check fails.

## Before anything (all must be true)

1. The R6 backup on the Mac is confirmed complete.
2. Jervis approves installing this, including publishing the aggregate scores. (The kit's `AUTHORIZED` scope says
   "private scoring"; it does not by itself approve publication.)
3. The owner files below exist. The script refuses with `not-authorized` without them. Do not invent them.

Kit paths, the kit's layout, the `profile.json` fields, and the contents of the approval marker and `AUTHORIZED` file
are not published: see the private runbook. `KIT_DIR` below is the kit's folder on the VM. The owner writes the
approval files (or Claude, only after Jervis says so).

## What a run does

- Copies the six seats, hashes and saves the copy, and only then draws a run id from system randomness. The id is
  saved before any deal is drawn; a resume reuses it.
- A failed scorer or verification gets its second attempt in the same run if at least 2.5 h remain before the next
  6-hour slot, otherwise in a later slot. After two failures the capture is given up (`scorer-failed`, `verify-failed`,
  or `verify-unavailable` when the verifier timed out or could not run). A finished receipt is kept, with its copy and
  export, for manual recovery (private runbook).
- Keeps 28 copies (about 110 MB each) and 56 exports (about 26 MB each), about 4.6 GB, plus any held for recovery.
  The profile's `spool_cap_bytes` covers copies and exports: over it, the oldest finished ones go first, and it fails
  with `spool-full` only if that is not enough. Receipts and the deal registry (about 12 MB a cycle) are never deleted
  and not counted. It skips with `low-disk` below 5 GB or the
  profile's `min_free_bytes`, whichever is higher.

## Time budget: not yet shown to fit

The kit allows at most 5000 s per scorer run. The kit's own speed canary (35% CPU) did 500 deals in 525 s and
recorded `forecast_did_not_fit`. Scaling its CPU time to 10,000 deals at 75% gives roughly 4300 s. That is an
estimate, not a measurement. The manual full run below decides it. If it does not finish, keep the timer off.

## VM-local settings (no secrets)

- `/etc/r6-cycle.env`: `KIT_DIR=...` and the `PATH` the kit's runtime needs.
- `/etc/systemd/system/r6-cycle.service.d/local.conf`: `ConditionPathExists=` for the owner approval file and
  `ReadWritePaths=KIT_DIR/r6-cycle-private` (systemd expands no variables in these). Exact lines: private runbook.

## Steps (after the above)

```sh
KIT_DIR=...                                   # private runbook
test -f ~/poker-publish/multiway-cfr/scripts/r6_cycle.py && echo present   # must print present (merged to main)
install -d -m 700 ~/r6-cycle ~/r6-cycle/bin ~/r6-cycle/public $KIT_DIR/r6-cycle-private
install -m 755 ~/poker-publish/multiway-cfr/scripts/r6_cycle.py ~/r6-cycle/bin/
cat ~/r6-trainer/state/r6a-fresh-v1/status.json > ~/r6-cycle/pace-before.json; date
sudo cp ~/poker-publish/deploy/r6-cycle/r6-cycle{.service,.timer,-verify.service} /etc/systemd/system/
# write /etc/r6-cycle.env and the drop-in (private runbook)
sudo systemctl daemon-reload
time sudo systemctl start r6-cycle.service     # one manual full run; the timer stays off
```

## Success checks

1. `journalctl -u r6-cycle -n 30` ends `cycle: ok`; record the wall time and the unit's peak memory.
2. `~/r6-cycle/public/r6-cycle-scores.json` has one row; `KIT_DIR/r6-cycle-private/jobs/*/row.json` exists.
3. Trainer pace: `systemctl is-active poker-r6a-fresh` is `active`, same `MainPID`, and traversals per hour during the
   run (from `status.json`) against the hour before. Report the number; Jervis decides if the slowdown is acceptable.
4. `journalctl -u r6-cycle-verify` says `main=True page=True`. The check starts when the run ends, waits 15 min, then
   tries up to 5 times 10 min apart (about 55 min; unit limit 90 min).
5. Only then: `sudo systemctl enable --now r6-cycle.timer`.

## Rollback

```sh
sudo systemctl disable --now r6-cycle.timer
sudo systemctl stop r6-cycle.service r6-cycle-verify.service
sudo rm /etc/systemd/system/r6-cycle{.service,.timer,-verify.service} /etc/r6-cycle.env
sudo rm -r /etc/systemd/system/r6-cycle.service.d && sudo systemctl daemon-reload
```

The trainer is untouched. Keep the cycle's private directory and `~/r6-cycle` (the receipts). To hide the card, first
move the outbox away, or the publisher imports it again:
`mv ~/r6-cycle/public/r6-cycle-scores.json ~/r6-cycle/outbox-hidden.json`. Then remove
`dashboard/r6-cycle-scores.json` from main.
