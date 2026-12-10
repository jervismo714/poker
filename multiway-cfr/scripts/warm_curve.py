"""Learning curves for warm-start (EV prior) vs cold-start training, scored against the rules + EV model.

Each stream trains in steps; after every step the average strategy is exported and played against the advisor's
rules + EV model (poker-advisor/tools/bot-vs-rules.js, duplicate deals, several processes). Results go to a JSON
file the dashboard tile reads:

    python scripts/warm_curve.py --prior ev-prior.json.gz --steps 6 --minutes 4 --out runs/warm-curve

``bot minus rules`` is bb/100 for the bot compared with the rules agent on the same deals, so 0 means "as good as EV".
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

from multiway_cfr import checkpoint

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "poker-advisor" / "tools" / "bot-vs-rules.js"


def train_step(stream: str, out_dir: Path, prior: Path | None, minutes: float, workers: int, seed: int,
               prior_args: list[str], league_args: list[str] = ()) -> None:
    cmd = [sys.executable, "-m", "multiway_cfr.train", "--players", "3", "--minutes", str(minutes),
           "--workers", str(workers), "--round-seconds", "30", "--out", str(out_dir / f"{stream}.pkl"),
           "--max-infosets", "3000000", "--seed", str(seed)]
    if prior is not None:
        cmd += ["--warm-start", str(prior), *prior_args]
    if stream.startswith("league"):
        cmd += list(league_args)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def checkpoint_size(stream: str, out_dir: Path) -> tuple[int, int]:
    head, table = checkpoint.load_table(out_dir / f"{stream}.ckpt")
    return head["iteration"], len(table)


def score(stream: str, out_dir: Path, iterations: int, deals: int, procs: int, ev_iterations: int,
          purify: float = 0.0) -> dict:
    blueprint = out_dir / f"{stream}.mwb.gz"
    subprocess.run([sys.executable, "-m", "multiway_cfr.export", str(out_dir / f"{stream}.pkl"), str(blueprint),
                    "--iterations", str(iterations)], check=True, stdout=subprocess.DEVNULL)
    jobs = [subprocess.Popen(["node", str(HARNESS), "--bot", str(blueprint), "--hands", str(deals // procs),
                              "--seed", str(seed), "--iterations", str(ev_iterations), "--purify", str(purify), "--json",
                              "--cache-dir", str(out_dir.parent / "rules-cache")],
                             stdout=subprocess.PIPE, text=True) for seed in range(1, procs + 1)]
    runs = [json.loads(job.communicate()[0]) for job in jobs]
    diffs = [r["diff"] for r in runs]
    ses = [r["diffSe"] for r in runs]
    n = len(runs)
    return {"botMinusRules": sum(diffs) / n, "purify": purify, "se": (sum(s * s for s in ses) ** 0.5) / n,
            "botVsRules": sum(r["botVsRules"] for r in runs) / n,
            "rulesVsBots": sum(r["rulesVsBots"] for r in runs) / n, "deals": deals,
            "blueprintMisses": sum(r["misses"] for r in runs)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, default=None, help="prior for the 'warm' and 'league*' streams")
    parser.add_argument("--out", type=Path, default=Path("runs/warm-curve"))
    parser.add_argument("--steps", type=int, default=6)
    parser.add_argument("--minutes", type=float, default=4.0, help="training minutes per step")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--deals", type=int, default=8000, help="duplicate deals per score (the rules answers are cached, so repeat scores are cheap)")
    parser.add_argument("--ev-iterations", type=int, default=200, help="Monte Carlo iterations for the rules agent")
    parser.add_argument("--purify", type=float, default=0.0, help="zero bot actions below this probability when scoring")
    parser.add_argument("--streams", default="warm,cold",
                        help="comma list; 'warm' and any name starting with 'league' use --prior, 'name=path' uses "
                             "that prior file (e.g. 'pb=pokerbench3.json.gz'), 'league*' streams also get --league-args")
    parser.add_argument("--league-args", default="--league 3",
                        help="extra train.py flags for league streams, e.g. '--league 3 --league-policy weighted'")
    parser.add_argument("--seed", type=int, default=1, help="training seed (step k uses seed*1000+k)")
    parser.add_argument("--prior-regret", type=float, default=None)
    parser.add_argument("--prior-strategy", type=float, default=None)
    parser.add_argument("--prior-fallback", type=float, default=None, help="0 = EV rows only, no equity rule")
    parser.add_argument("--publish", type=Path, default=None,
                        help="also copy the curve here after each point (the hosted dashboard reads dashboard/warm-curve.json)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    curve_path = args.out / "curve.json"
    curve = json.loads(curve_path.read_text()) if curve_path.exists() else {"streams": {}}
    for step in range(args.steps):
        for spec in args.streams.split(","):
            stream, _, own_prior = spec.partition("=")
            prior = Path(own_prior) if own_prior else None if stream == "cold" else args.prior
            if stream != "cold" and prior is None:
                parser.error(f"stream '{stream}' needs --prior or '{stream}=path'")
            prior_args = [f"--prior-{name}={value}" for name in ("regret", "strategy", "fallback")
                          if (value := getattr(args, f"prior_{name}")) is not None]
            train_step(stream, args.out, prior, args.minutes, args.workers,
                       args.seed * 1000 + step, prior_args, shlex.split(args.league_args))
            iterations, infosets = checkpoint_size(stream, args.out)
            point = {"step": step + 1, "iterations": iterations, "infosets": infosets,
                     "trainMinutes": (step + 1) * args.minutes, "scoredAt": int(time.time()),
                     **score(stream, args.out, iterations, args.deals, args.workers, args.ev_iterations, args.purify)}
            curve["streams"].setdefault(stream, []).append(point)
            curve_path.write_text(json.dumps(curve, indent=1))
            if args.publish is not None:
                args.publish.write_text(json.dumps(curve, indent=1))
            print(f"{stream:>5} step {step + 1}: {iterations:>9,} iters {infosets:>9,} infosets  "
                  f"bot minus rules {point['botMinusRules']:+7.1f} ± {point['se']:.1f} bb/100  "
                  f"(blueprint misses {point['blueprintMisses']})", flush=True)


if __name__ == "__main__":
    main()
