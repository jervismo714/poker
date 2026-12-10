# Linear CFR with negative-regret pruning (`train.py --lcfr`)

The default solver is CFR+ (regrets floored at zero, linear averaging, zero-regret pruning after a warm-up).
`--lcfr` switches to the Pluribus recipe:

- **Linear CFR.** Each regret update is weighted by the iteration number `t` (capped by `--lcfr-until`), which is the same
  direction as discounting old regret by `t / (t + 1)`. Regrets are no longer floored at zero; they are clipped at
  `-regret_floor * t` chips (`--regret-floor`, default 50,000) so a long-dead action can recover.
- **Negative-regret pruning.** After `--prune-after` iterations (default 20,000) the traverser skips an action whose regret is
  below `-prune_threshold * t` (`--prune-threshold`, default 5,000 chips). The skip chance ramps from 0 at that limit to 0.9 at
  twice the limit, so only clearly dominated actions are dropped and each still gets walked now and then. A skipped action keeps
  its regret unchanged on that visit.
- **Warm start.** The EV prior's regret seed is multiplied by the same `t`, so it keeps its strength relative to the updates.
- **Not compatible with CFR+ files.** Regrets are on another scale, so `train.py` refuses to resume a checkpoint of the other mode,
  `merge.py` refuses to mix them, and LCFR checkpoints carry `regret_mode: "lcfr"`. The shared co-training pool stays CFR+.
- `--iterations N` stops training once the solver has done N iterations (checked each round), for same-iteration comparisons.

No convergence guarantee in 3+ player games; this is an experiment in speed per iteration and strength per iteration.
