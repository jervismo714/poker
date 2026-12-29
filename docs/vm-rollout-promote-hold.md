STATUS: SUPERSEDED, DO NOT RUN (15 Dec 2026; poker-exploit6 has since been replaced by R6)

# VM rollout: hold promotion in poker-exploit6 (15 Dec 2026)

For the Claude Code session on Jervis's Mac (folder `poker`). Jervis approved this on 15 Dec: pause automatic
promotion, keep training and scoring exactly as they are, keep R4-v1, the field, the league, checkpoints and history.
Do not roll back R4-v1. Never reboot the VM. Stop and report if any check fails.

What changes: one flag, `--promote-hold`. Scores still compute the field score, the field's side scores, the training
mix and the guard; a score that passes is recorded as `would_promote` and `field.pkl` / `league/` are not touched.
Not a run setting, so the run stays 6人-R4. Training opponents are unchanged: the flag is read only by the scorer.
Side effect: the restart puts the next SCORE 120 minutes after the restart (same as any restart).

## Steps (one ssh session to `ubuntu@<VM>`, key `~/.ssh/oracle_poker`)

```sh
cd ~/poker-exploit9 && git pull --ff-only && git log -1 --oneline
sha256sum ~/exploit6/field.pkl ~/exploit6/league/*.pkl | tee ~/promote-hold-before.sha
cp /etc/systemd/system/poker-exploit6.service ~/poker-exploit6.service.bak-hold
python3 multiway-cfr/scripts/exploit_unit.py /etc/systemd/system/poker-exploit6.service --flag promote-hold > /tmp/u
diff <(tr ' ' '\n' < /etc/systemd/system/poker-exploit6.service) <(tr ' ' '\n' < /tmp/u)   # only: > --promote-hold
sudo cp /tmp/u /etc/systemd/system/poker-exploit6.service && sudo systemctl daemon-reload && sudo systemctl restart poker-exploit6
```

## Checks

1. `systemctl is-active poker-exploit6` → `active`.
2. `systemctl cat poker-exploit6 | grep -o -- '--promote-hold\|--promote \|--league [0-9]*\|--[a-z]*-share [0-9.]*'`:
   `--promote-hold` present; `--promote`, `--league 4` and every `--*-share` value as before (the diff above showed
   only the one added flag).
3. Within 10 minutes: `tail -n 40 ~/exploit6.log` shows `seat N: … traversals` lines (a `SystemExit: 0` traceback
   right after the restart is the old process leaving).
4. `sha256sum -c ~/promote-hold-before.sha` → all OK (now, and again after the next SCORE).
5. After the next SCORE (~120 min after the restart): `grep SCORE ~/exploit6.log | tail -1` shows label `6人-R4-v…`
   (same run), no `(promoted to the field)`; if it passed the test it says `(would be promoted; held by --promote-hold)`.

## Rollback

```sh
sudo cp ~/poker-exploit6.service.bak-hold /etc/systemd/system/poker-exploit6.service && sudo systemctl daemon-reload && sudo systemctl restart poker-exploit6
```

Resuming automatic promotion is not approved: do not roll back unless Jervis asks.
