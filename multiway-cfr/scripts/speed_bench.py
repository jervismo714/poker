#!/usr/bin/env python3
"""Training speed check: traversals per second of one 6-max seat, with the real rules bot or the lookup table.

    PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --mode real
    PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --mode table --table /tmp/rules-table-0.json.gz

The opponents are the 6人-R3 shares (rules 0.2, real-table 0.3, TAG 0.1, aggro 0.1, pool/LAG/counter/shover 0.05),
with the BlackRain TAG standing in for the promoted field, so it runs anywhere without a champion file. It writes
nothing but the table file (``--table``, kept between runs so a second run starts from what the first learned) and
prints one line every minute and a summary; ``--dcfr`` also applies a Discounted CFR step every minute and times it;
``--coarse-spots`` and ``--runouts N`` train as ``exploit`` does with them (the summary gives visits per spot).
"""

from __future__ import annotations

import argparse
import resource
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from multiway_cfr.blackrain import BlackRainTag  # noqa: E402
from multiway_cfr.exploit import Exploiter  # noqa: E402
from multiway_cfr.game import DEFAULT_CONFIG  # noqa: E402
from multiway_cfr.rules_bot import RulesBot  # noqa: E402
from multiway_cfr.rules_table import RulesTable  # noqa: E402
from multiway_cfr.styles import AggroStation, CounterTag, LooseAggressive, Population, RealPool, Shover  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--minutes", type=float, default=5.0)
    parser.add_argument("--mode", choices=("real", "table"), default="real")
    parser.add_argument("--table", type=Path, help="table file to start from and save to (--mode table)")
    parser.add_argument("--seat", type=int, default=0)
    parser.add_argument("--rules-iterations", type=int, default=300)
    parser.add_argument("--dcfr", action="store_true")
    parser.add_argument("--coarse-spots", action="store_true", help="key rows as exploit --coarse-spots does")
    parser.add_argument("--runouts", type=int, default=0, help="as exploit --runouts")
    parser.add_argument("--exact-river", action="store_true", help="as exploit --exact-river")
    parser.add_argument("--real-legacy-sizes", action="store_true",
                        help="the real-table opponent with its old bet sizing, as the VM's 6人-R3/R4 runs train")
    parser.add_argument("--monster-on-board", action="store_true", help="blackrain.MONSTER_ON_BOARD on (fix 8)")
    parser.add_argument("--new-lineups", action="store_true", help="styles.LEGACY_LINEUPS off (fix 7)")
    args = parser.parse_args()
    if args.monster_on_board:
        from multiway_cfr import blackrain
        blackrain.MONSTER_ON_BOARD = True
    if args.new_lineups:
        from multiway_cfr import styles
        styles.LEGACY_LINEUPS = False
    cfg = replace(DEFAULT_CONFIG, players=6)
    rules = RulesBot(args.rules_iterations)
    table = None
    if args.mode == "table":
        table = RulesTable(rules)
        if args.table is not None and args.table.exists():
            table.load(args.table)
    s = args.seat
    me = Exploiter(cfg, table.choose if table else rules.choose, BlackRainTag(seed=100 + s).choose, s, 0.2, seed=s,
                   tag=BlackRainTag(seed=200 + s).choose, tag_share=0.1, pool=Population(seed=300 + s).choose,
                   pool_share=0.05, lag=LooseAggressive(seed=400 + s).choose, lag_share=0.05,
                   counter=CounterTag(seed=500 + s).choose, counter_share=0.05,
                   aggro=AggroStation(seed=600 + s).choose, aggro_share=0.1, shover=Shover(seed=700 + s).choose,
                   shover_share=0.05, real=RealPool(seed=800 + s, legacy_sizes=args.real_legacy_sizes).choose,
                   real_share=0.3)
    if args.coarse_spots:
        from multiway_cfr import coarse
        me.spot_keys = coarse.KIND
    me.runouts = args.runouts
    me.exact_river = args.exact_river
    start = last = time.time()
    count = 0
    dcfr_ms = []
    try:
        while time.time() - start < args.minutes * 60:
            me.train(10)
            if time.time() - last >= 60:
                if args.dcfr:
                    t0 = time.perf_counter()
                    me.discount()
                    dcfr_ms.append((time.perf_counter() - t0) * 1000)
                rate = (me.iteration - count) / (time.time() - last)
                count, last = me.iteration, time.time()
                extra = f", table answers {table.hit_rate():.0%}" if table else ""
                print(f"{(last - start) / 60:4.1f} min: {rate:6.1f} traversals/s, {rules.misses:,} rules calls{extra}",
                      flush=True)
    finally:
        rules.close()
        if table is not None and args.table is not None:
            table.save(args.table)
    elapsed = time.time() - start
    print(f"{args.mode}: {me.iteration:,} traversals in {elapsed / 60:.1f} min = {me.iteration / elapsed:.1f}/s, "
          f"{rules.misses:,} rules calls, {len(me.nodes):,} spots"
          + (f", table answered {table.hit_rate():.0%} of rules decisions ({len(table.sure):,} sure keys)" if table else "")
          + (f", DCFR step {sum(dcfr_ms) / len(dcfr_ms):.0f} ms" if dcfr_ms else ""))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(f"peak memory {peak / (1 << 20) if sys.platform == 'darwin' else peak / 1024:.0f} MB (this process)")
    visits = sum(me.visits.values())
    if visits:  # how much each row learns from: more visits per spot = less noise per row
        ready = sum(v for v in me.visits.values() if v >= 30)
        print(f"rows ({'coarse' if args.coarse_spots else 'exact'} keys): {visits / max(len(me.visits), 1):.1f} visits per "
              f"spot, {ready / visits:.0%} of visits in spots seen 30+ times")


if __name__ == "__main__":
    main()
