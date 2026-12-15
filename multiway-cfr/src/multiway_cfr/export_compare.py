"""Paired comparison of exported 6-max bots (15 Dec 2026 review, approved by Jervis): read-only, runs on the Mac.

    PYTHONPATH=src python3 -m multiway_cfr.export_compare --layer R4=~/cmp/r4 --layer R3=~/cmp/r3 \\
        --champion ~/cmp/champion.pkl --unit ~/cmp/poker-exploit6.service --out ~/cmp/results --jobs 6

Each ``--layer NAME=DIR`` is a COPY of an exploit workdir (``seat*.ckpt``, and ``field.pkl`` for variant B); nothing
in it is written. ``--unit [NAME=]FILE`` is ``systemctl cat poker-exploit6`` saved to a file, for every layer or for the
named one (6人-R3 rows were trained under the pre-R4 unit, ``~/poker-exploit6.service.bak-r4``): the export settings
(min visits, row margin, preferences) and the scoring ones (base, luck samples) are read from it, so C is the VM's
own export.

Variants (``--variants``, default all):

* ``A``  bare base: no learned rows (the 3-handed champion when folded to the button, else the base bot)
* ``A0`` the champion's own rows only, merged the way ``exploit.snapshot`` merges them (should equal A)
* ``B``  the promoted field (``field.pkl``), as the VM's field plays it
* ``C``  the current export (unit settings)
* ``D``  C with the TAG slack off (TAG preference degree kept)
* ``E``  C with the TAG preference off (call preference kept)
* ``P``  plain greedy: no preference at all, the unit's margin
* ``F``  C's preflop rows only
* ``G``  C's postflop rows only
* ``H``  C with the row margin applied to preference rows too
* ``X3`` C with fix 3 (``learned(strict_exempt=True)``): only the rows of a preference that is on skip the margin
* ``X4`` C with fix 4 (``learned(drop_ties=True)``): rows of an exact tie left to the base

Opponents (``--opponents``): ``rules`` (rules + EV, the bot's duplicate gain over it, as the VM's headline score),
``real`` (RealPool, fair sizes), ``real-legacy`` (RealPool as the VM trains and scores against it), ``tag``,
``aggro``, ``pool``, ``lag``, ``counter``, ``shover`` (the VM's other scripted scores), ``league`` (the VM's field
seats: champion, W, B), ``raiser`` (a scripted high-frequency raiser), ``d`` (a table of variant D). Every variant plays the same deals with the same seeds, and each bot's random draws are re-seeded per deal
and seat, so where two variants play a deal alike they score it alike: differences are paired per deal.

``--old-scorer`` repeats every pair with the pre-15-Dec all-in settlement (``legacy_settle``), so the effect of that
bug on each score can be read off; the VM's old ``real`` score is ``real-legacy`` with ``--old-scorer``.
``--seed-offset`` moves every opponent to fresh deals (the final check on unseen deals).

Writes ``<out>/<layer>-<variant>-<opponent>[-old].json`` (per-deal luck-adjusted gains, time, peak memory) and
``<out>/<layer>-<variant>-stats.json``, skipping files already there (a stopped run resumes; ``manifest.json``
holds the run to one code / config / seed bundle and every skipped file is checked), then
``<out>/report.md``: bb/100 with 95% CI, paired 95% CI against A and against C, VPIP / PFR / 3-bet.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import random
import resource
import shlex
import sys
import time
import zlib
from dataclasses import replace
from pathlib import Path

from . import abstraction, exploit, playstats, safe_pickle
from .blackrain import BlackRainTag
from .bots import Policy
from .exploit import Exploiter, League, Overlay, Preference, checkpoint_path, fallback, load_field
from .game import CALL, FOLD, Config
from .hybrid import Hybrid, gains_adjusted, load
from .rules_bot import DEFAULT_ITERATIONS, WORKER
from .rules_table import RulesTable
from .styles import AggroStation, CounterTag, LooseAggressive, Population, RealPool, Shover

VARIANTS = {
    "A": "bare base (no learned rows)",
    "A0": "champion rows only, merged as the VM merges them",
    "B": "promoted field (field.pkl)",
    "C": "current export",
    "D": "TAG slack off",
    "E": "TAG preference off",
    "P": "plain greedy (no preference)",
    "F": "preflop rows only",
    "G": "postflop rows only",
    "H": "row margin on preference rows too",
    "X3": "fix 3: margin exemption only for preferences that are on",
    "X4": "fix 4: rows of an exact tie left to the base",
    "W": "first field of the run (league/v0.pkl)",
}
OPPONENTS = ("rules", "real", "real-legacy", "tag", "aggro", "pool", "lag", "counter", "shover", "league", "raiser", "d")
SEEDS = {"rules": exploit.SCORE_SEED, "tag": exploit.SCORE_SEED + 1, "aggro": exploit.SCORE_SEED + 4,
         "real": exploit.SCORE_SEED + 6, "real-legacy": exploit.SCORE_SEED + 6,
         # the VM's own score deals: counter shares tag's and lag shares aggro's, so those pairs are not independent
         "counter": exploit.SCORE_SEED + 1, "pool": exploit.SCORE_SEED + 2, "lag": exploit.SCORE_SEED + 4,
         "shover": exploit.SCORE_SEED + 5, "league": exploit.SCORE_SEED + 7, "raiser": exploit.SCORE_SEED + 8,
         "d": exploit.SCORE_SEED + 9}
Z95 = 1.96


def unit_options(text: str) -> dict[str, str | bool]:
    """``--name value`` and bare ``--flag`` words of the unit's ExecStart line, by name (dashes as underscores)."""
    joined = text.replace("\\\n", " ")
    line = next((ln for ln in joined.splitlines() if ln.strip().startswith("ExecStart=")), "")
    words = shlex.split(line.partition("=")[2])
    out: dict[str, str | bool] = {}
    i = 0
    while i < len(words):
        word = words[i]
        if word.startswith("--"):
            name, eq, value = word[2:].partition("=")
            key = name.replace("-", "_")
            if eq:
                out[key] = value
            elif i + 1 < len(words) and not words[i + 1].startswith("--"):
                out[key] = words[i + 1]
                i += 1
            else:
                out[key] = True
        i += 1
    return out


def preference_from(opts: dict) -> Preference | None:
    pref = Preference(float(opts.get("prefer_call", 1.0)), float(opts.get("call_slack", 0.0)),
                      str(opts.get("prefer_call_sizes", "h")), float(opts.get("prefer_tag_preflop", 1.0)),
                      float(opts.get("tag_preflop_slack", 0.0)))
    return pref if pref.active() else None


def _without_tag(pref: Preference | None, keep_degree: bool) -> Preference | None:
    if pref is None:
        return None
    out = replace(pref, tag_slack=0.0, tag_degree=pref.tag_degree if keep_degree else 1.0)
    return out if out.active() else None


def is_preflop(name: str) -> bool:
    return "/" not in name.split(":", 2)[2].partition("#")[0]


def export_rows(me: Exploiter, min_visits: int, margin: float, pref: Preference | None,
                margin_on_preference: bool = False, strict_exempt: bool = False) -> dict[str, list[float]]:
    """``me.learned`` under ``pref``; with ``margin_on_preference`` the margin test covers preference rows too."""
    me.preference = pref
    if not margin_on_preference or margin <= 0.0:
        return me.learned(min_visits, margin, strict_exempt)
    rows = {k: p for k, p in me.strategy().items() if me.visits[k] >= min_visits and max(p) == 1.0}
    out = {}
    for name, (regret, _) in me.nodes.pairs():
        if name in rows:
            ranked = sorted(regret, reverse=True)
            if ranked[0] > 0.0 and (len(ranked) < 2 or ranked[0] - ranked[1] >= margin * ranked[0]):
                out[name] = rows[name]
    return out


def variant_rows(workdir: Path, cfg: Config, champion: dict, opts: dict, wanted: list[str]) -> dict[str, dict]:
    """Rows of each wanted variant for one layer (the champion's rows are part of A0 only)."""
    min_visits = int(opts.get("min_visits", exploit.MIN_VISITS))
    margin = float(opts.get("row_margin", 0.0))
    pref = preference_from(opts)
    learned = ("A", "C", "D", "E", "P", "F", "G", "H", "X3", "X4")
    out: dict[str, dict] = {name: {} for name in wanted if name in learned}
    for seat in range(cfg.players):
        path = checkpoint_path(workdir, seat)
        if not path.exists():
            continue
        me = Exploiter(cfg, None, None, seat, 0.0)
        me.load(path)
        current = export_rows(me, min_visits, margin, pref)
        for name, rows in (("C", current), ("X4", {k: v for k, v in current.items() if not exploit.is_tie(v)}), ("F", {k: v for k, v in current.items() if is_preflop(k)}),
                           ("G", {k: v for k, v in current.items() if not is_preflop(k)})):
            if name in out:
                out[name].update(rows)
        for name, p, on_pref in (("D", _without_tag(pref, True), False), ("E", _without_tag(pref, False), False),
                                 ("P", None, False), ("H", pref, True)):
            if name in out:
                out[name].update(export_rows(me, min_visits, margin, p, on_pref))
        if "X3" in out:
            out["X3"].update(export_rows(me, min_visits, margin, pref, strict_exempt=True))
        del me
    if "A0" in wanted:
        out["A0"] = dict(champion)
    if "W" in wanted:
        path = workdir / exploit.LEAGUE_DIR / "v0.pkl"
        if not path.exists():
            print(f"{workdir}: no league/v0.pkl, variant W skipped", flush=True)
        else:
            state = safe_pickle.loads(path.read_bytes())
            if state.get("abstraction") != abstraction.signature() or state.get("version") != 0:
                raise SystemExit(f"{path} is not a version 0 field of this abstraction")
            out["W"] = state["strategy"]
    if "B" in wanted:
        field = load_field(workdir)
        if field is None:
            print(f"{workdir}: no field.pkl, variant B skipped", flush=True)
        else:
            out["B"] = field[0]
    return {name: out[name] for name in wanted if name in out}


class Reseeded:
    """A policy whose random draws restart per deal and seat, so two variants that play a deal alike score it alike."""

    def __init__(self, policy: Policy, rngs: list[random.Random], seed: int) -> None:
        self.policy, self.rngs, self.seed, self.key = policy, rngs, seed, None

    def __call__(self, state, player: int) -> str:
        key = (id(state.deal), player)
        if key != self.key:
            self.key = key
            base = zlib.crc32(f"{self.seed}|{state.deal.hole}|{state.deal.board}|{player}".encode())
            for i, rng in enumerate(self.rngs):
                rng.seed(base + i)
        return self.policy(state, player)


class PerCall:
    """Like ``Reseeded`` for a policy that sits in several seats at once: its draws are seeded by every decision."""

    def __init__(self, policy: Policy, rngs: list[random.Random], seed: int) -> None:
        self.policy, self.rngs, self.seed = policy, rngs, seed

    def __call__(self, state, player: int) -> str:
        base = zlib.crc32(f"{self.seed}|{state.deal.hole}|{state.deal.board}|{player}|{state.history}".encode())
        for i, rng in enumerate(self.rngs):
            rng.seed(base + i)
        return self.policy(state, player)


def raiser(share: float = 0.5, seed: int = 7) -> Policy:
    """A scripted high-frequency raiser (stress test): the smallest raise on ``share`` of its turns, picked by the
    spot, else what the BlackRain TAG would do."""
    tag = BlackRainTag(seed=seed).choose

    def choose(state, player: int) -> str:
        raises = [a for a in state.legal_actions() if a not in (FOLD, CALL)]
        key = f"{seed}|{player}|{state.deal.hole[player]}|{state.history}".encode()
        if raises and zlib.crc32(key) % 1000 < share * 1000:
            return raises[0]
        return tag(state, player)

    return choose


def make_bot(rows: dict, champion: dict, cfg3: Config, rules: Policy | None, base: str, seed: int) -> Reseeded:
    hybrid = Hybrid(champion, cfg3, fallback(rules, base))
    overlay = Overlay(rows, hybrid.choose)
    return Reseeded(overlay.choose, [overlay.agent.rng, hybrid.agent.rng], seed)


def opponent(name: str, rules_policy: Policy | None) -> Policy:
    if name == "rules":
        return rules_policy
    if name == "real":
        return RealPool(seed=7).choose
    if name == "real-legacy":
        return RealPool(seed=7, legacy_sizes=True).choose
    if name == "tag":
        return BlackRainTag(seed=7).choose
    if name == "aggro":
        return AggroStation(seed=7).choose
    if name == "pool":
        return Population(seed=11).choose
    if name == "lag":
        return LooseAggressive(seed=7).choose
    if name == "counter":
        return CounterTag(seed=7).choose
    if name == "shover":
        return Shover(seed=7).choose
    if name == "raiser":
        return raiser()
    raise SystemExit(f"unknown opponent {name!r}; use {', '.join(OPPONENTS)}")


def field_opponent(name: str, rules: Policy | None, base: str) -> Policy:
    """``league``: the VM's field seats (champion hybrid, W, B); ``d``: a table of variant D."""
    s = _SHARED
    members = []
    for i, rows in enumerate([{}, *s["league"]] if name == "league" else [s["d_rows"]]):
        bot = make_bot(rows, s["champion"], s["cfg3"], rules, base, 0)
        members.append(PerCall(bot.policy, bot.rngs, 900 + i))
    return League(members, seed=7).choose if len(members) > 1 else members[0]


def peak_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 1e6 if sys.platform == "darwin" else peak / 1e3  # bytes on macOS, kilobytes on Linux


_SHARED: dict = {}  # filled in the parent before the workers fork, so the rows are shared copy-on-write


def _rules(iterations: int) -> Policy:
    from .rules_bot import RulesBot

    if "rules" not in _SHARED:
        _SHARED["rules"] = RulesBot(iterations).choose
    return _SHARED["rules"]


def _run(job: tuple) -> tuple[str, float]:
    kind, layer, variant, opp, old, path = job
    s = _SHARED
    base, luck = s["base"][layer], s["luck"][layer]
    needs_rules = base == "rules" or opp == "rules" or kind == "stats"
    rules = _rules(s["rules_iterations"]) if needs_rules else None
    table = None
    if s.get("rules_table") and rules is not None:  # frozen: a miss goes to the real bot and teaches nothing
        real = _SHARED["rules"].__self__
        table = RulesTable(real)
        table.learn = False
        table.load(s["rules_table"], [])
        if not table.sure:
            raise SystemExit(f"{s['rules_table']}: nothing loaded (another rules version or number of draws?)")
        rules = table.choose
    rows = s["rows"][layer][variant]
    bot = make_bot(rows, s["champion"], s["cfg3"], rules, base, 77)
    start = time.time()
    if kind == "stats":
        result = playstats.observe(bot, rules, s["cfg"], s["stats_deals"], seed=4242 + s["seed_offset"])
        result = {k: v for k, v in result.items() if k != "sizing"}
    else:
        seed = SEEDS[opp] + s["seed_offset"]
        villain = field_opponent(opp, rules, base) if opp in ("league", "d") else opponent(opp, rules)
        raw, adjusted = gains_adjusted(bot, villain, s["cfg"], s["deals"][opp], seed,
                                       exploit.SCORE_EQUITY, luck, legacy_settle=old)
        result = {"raw": [round(x, 4) for x in raw], "adjusted": [round(x, 4) for x in adjusted], "seed": seed,
                  "luck": luck, "base": base, "old_scorer": old}
    if table is not None:
        result["table_hit_rate"] = round(table.hit_rate(), 4)
    result.update({"layer": layer, "variant": variant, "opponent": opp, "rows": len(rows),
                   "seconds": round(time.time() - start, 1), "peak_mb": round(peak_mb(), 1)})
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(result))
    tmp.replace(path)
    return path.name, result["seconds"]


def mean_ci(values: list[float]) -> tuple[float, float]:
    """bb/100 and the half-width of its 95% interval, from per-deal gains in big blinds."""
    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    return mean * 100, Z95 * math.sqrt(var / n) * 100


def paired(a: list[float], b: list[float]) -> tuple[float, float]:
    """``a`` minus ``b`` per deal: bb/100 and its 95% half-width (the deals must be the same ones)."""
    if len(a) != len(b):
        raise ValueError(f"not the same deals: {len(a)} and {len(b)} of them")
    return mean_ci([x - y for x, y in zip(a, b)])


def _sha(*paths: Path) -> str:
    h = hashlib.sha256()
    for path in paths:
        h.update(path.name.encode())
        h.update(path.read_bytes())
    return h.hexdigest()[:16]


def manifest(args, layers: dict, units: dict, deals: dict) -> dict:
    """Everything a result file depends on besides its own name (15 Dec review: a resumed directory used to keep
    results of other code, configs or seeds)."""
    code = sorted(Path(__file__).parent.glob("*.py")) + sorted((WORKER.resolve().parents[1] / "src").glob("*.js"))
    out = {"code": _sha(*code, WORKER), "champion": _sha(args.champion), "seed_offset": args.seed_offset,
           "deals": deals, "stats_deals": args.stats_deals, "rules_iterations": args.rules_iterations,
           "rules_table": _sha(args.rules_table) if args.rules_table else None}
    for name, folder in layers.items():
        folder = Path(folder).expanduser()
        files = sorted(folder.glob("seat*.ckpt")) + sorted(folder.glob("field.pkl")) + sorted(folder.glob("league/v*.pkl"))
        out[name] = {"files": _sha(*files), "unit": _sha(Path(units.get(name, units.get("*"))).expanduser())}
    return out


def same_bundle(out: Path, now: dict) -> None:
    """Keep one code / config / seed bundle per result directory."""
    path = out / "manifest.json"
    if not path.exists():
        if any(out.glob("*.json")):
            raise SystemExit(f"{out} has results and no manifest.json: use a new directory")
        path.write_text(json.dumps(now, indent=1, sort_keys=True))
        return
    before = json.loads(path.read_text())
    if changed := sorted(k for k in set(before) | set(now) if k != "deals" and before.get(k) != now.get(k)):
        raise SystemExit(f"{out} was made with another {', '.join(changed)}: use a new directory")
    if before["deals"] != now["deals"]:
        raise SystemExit(f"{out} was made with other deal counts: use a new directory")


def check_result(path: Path, job: tuple, deals: dict, seed_offset: int) -> None:
    """A file a resumed run would skip must be a whole result of that very job."""
    kind, layer, variant, opp = job[0], job[1], job[2], job[3]
    r = json.loads(path.read_text())
    ok = (r.get("layer"), r.get("variant")) == (layer, variant)
    if kind == "score":
        ok = ok and r.get("opponent") == opp and r.get("seed") == SEEDS[opp] + seed_offset \
            and len(r.get("adjusted", ())) == deals[opp] == len(r.get("raw", ()))
    if not ok:
        raise SystemExit(f"{path} is not the result its name says: use a new directory")


def _ci(pair: tuple[float, float]) -> str:
    return f"{pair[0]:+.1f} ± {pair[1]:.1f}"


def report(out: Path, layers: list[str], variants: list[str], opponents: list[str]) -> str:
    def read(name: str) -> dict | None:
        path = out / name
        return json.loads(path.read_text()) if path.exists() else None

    lines = ["# Paired comparison", "", "bb/100, luck-adjusted, ± 95% CI; 'vs A' and 'vs C' are paired per deal.", ""]
    for layer in layers:
        for suffix, title in (("", ""), ("-old", " (old all-in settlement)")):
            for opp in opponents:
                got = {v: read(f"{layer}-{v}-{opp}{suffix}.json") for v in variants}
                if not any(got.values()):
                    continue
                lines += [f"## {layer} vs {opp}{title}", "",
                          "| variant | rows | bb/100 | vs A | vs C | s | MB |", "|---|---|---|---|---|---|---|"]
                for v in variants:
                    r = got[v]
                    if r is None:
                        continue
                    cells = [f"{v} {VARIANTS[v]}", str(r["rows"]), _ci(mean_ci(r["adjusted"]))]
                    for ref in ("A", "C"):
                        other = got.get(ref)
                        cells.append(_ci(paired(r["adjusted"], other["adjusted"])) if other and ref != v else "")
                    cells += [str(r["seconds"]), str(r["peak_mb"])]
                    lines.append("| " + " | ".join(cells) + " |")
                lines.append("")
        for opp in opponents:  # how much the settlement bug moved each score
            pairs = [(v, read(f"{layer}-{v}-{opp}.json"), read(f"{layer}-{v}-{opp}-old.json")) for v in variants]
            pairs = [(v, new, old) for v, new, old in pairs if new and old]
            if pairs:
                lines += [f"## {layer} vs {opp}: fixed minus old settlement", "", "| variant | change |", "|---|---|"]
                lines += [f"| {v} | {_ci(paired(new['adjusted'], old['adjusted']))} |" for v, new, old in pairs]
                lines.append("")
        stats = {v: read(f"{layer}-{v}-stats.json") for v in variants}
        if any(stats.values()):
            lines += [f"## {layer}: how it plays at a rules + EV table", "",
                      "| variant | VPIP | PFR | 3-bet | c-bet |", "|---|---|---|---|---|"]
            lines += [f"| {v} | {st.get('vpip')} | {st.get('pfr')} | {st.get('threebet')} | {st.get('cbet')} |"
                      for v, st in stats.items() if st]
            lines.append("")
    text = "\n".join(lines)
    (out / "report.md").write_text(text)
    return text


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--layer", action="append", required=True, help="NAME=DIR, a copy of an exploit workdir")
    parser.add_argument("--champion", type=Path)
    parser.add_argument("--trust-unsigned", action="store_true")
    parser.add_argument("--unit", action="append", default=[],
                        help="[LAYER=]FILE: systemctl cat poker-exploit6 saved to a file (every layer, or the named one)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--variants", default=",".join(VARIANTS))
    parser.add_argument("--opponents", default=",".join(OPPONENTS))
    parser.add_argument("--deals", default="rules=2500,real=1000,real-legacy=1000,tag=2500,aggro=1000",
                        help="deals per opponent")
    parser.add_argument("--stats-deals", type=int, default=3000, help="0 skips VPIP / PFR / 3-bet")
    parser.add_argument("--old-scorer", action="store_true", help="also score with the old all-in settlement")
    parser.add_argument("--seed-offset", type=int, default=0, help="fresh deals for every opponent (unseen check)")
    parser.add_argument("--jobs", type=int, default=max(1, (multiprocessing.cpu_count() or 2) - 2))
    parser.add_argument("--rules-iterations", type=int, default=DEFAULT_ITERATIONS,
                        help="rules + EV equity draws (the VM scores with the default, not the training value)")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--rules-table", type=Path,
                        help="answer rules + EV from this frozen table where it is sure (needs --rules-iterations 300)")
    args = parser.parse_args(argv)

    layers = dict(item.split("=", 1) for item in args.layer)
    variants = [v for v in args.variants.split(",") if v]
    opponents = [o for o in args.opponents.split(",") if o]
    if bad := [v for v in variants if v not in VARIANTS]:
        parser.error(f"unknown variants {bad}")
    if bad := [o for o in opponents if o not in OPPONENTS]:
        parser.error(f"unknown opponents {bad}")
    args.out.mkdir(parents=True, exist_ok=True)
    if args.report_only:
        print(report(args.out, list(layers), variants, opponents))
        return
    if args.champion is None or not args.unit:
        parser.error("--champion and --unit are needed to score")
    units = dict(item.split("=", 1) if "=" in item and item.split("=", 1)[0] in layers else ("*", item)
                 for item in args.unit)
    if missing := [name for name in layers if name not in units and "*" not in units]:
        parser.error(f"no --unit for {missing}")
    opts = {name: unit_options(Path(units.get(name, units.get("*"))).expanduser().read_text()) for name in layers}
    champion, cfg3 = load(args.champion, args.trust_unsigned)
    cfg = replace(cfg3, players=6)
    deals = {o: 1000 for o in ("pool", "lag", "counter", "shover", "league", "raiser", "d")}
    deals.update({k: int(v) for k, v in (item.split("=") for item in args.deals.split(","))})
    if missing := [o for o in opponents if o not in deals]:
        parser.error(f"--deals has no count for {missing}")
    same_bundle(args.out, manifest(args, layers, units, deals))
    _SHARED.update(rules_table=args.rules_table, champion=champion, cfg3=cfg3, cfg=cfg, rules_iterations=args.rules_iterations, deals=deals,
                   stats_deals=args.stats_deals, seed_offset=args.seed_offset, rows={},
                   base={n: str(o.get("base", exploit.BASE)) for n, o in opts.items()},
                   luck={n: int(o.get("luck_samples", 0)) for n, o in opts.items()})
    for layer, folder in layers.items():
        o = opts[layer]
        print(f"{layer} unit: base {_SHARED['base'][layer]}, luck {_SHARED['luck'][layer]}, min visits "
              f"{o.get('min_visits', exploit.MIN_VISITS)}, margin {o.get('row_margin', 0)}, preference {preference_from(o)}",
              flush=True)
        extra = (["W", "B"] if "league" in opponents else []) + (["D"] if "d" in opponents else [])
        rows = variant_rows(Path(folder).expanduser(), cfg, champion, o, variants + [v for v in extra if v not in variants])
        if "league" in opponents:
            _SHARED["league"] = [rows["W"], rows["B"]]  # one layer at a time with these opponents
        if "d" in opponents:
            _SHARED["d_rows"] = rows["D"]
        if len(layers) > 1 and ("league" in opponents or "d" in opponents):
            parser.error("the league and d opponents take one --layer")
        _SHARED["rows"][layer] = {v: rows[v] for v in variants if v in rows}
        print(f"{layer}: " + ", ".join(f"{v} {len(r)} rows" for v, r in _SHARED["rows"][layer].items()), flush=True)
    jobs = []
    for layer in layers:
        for v in _SHARED["rows"][layer]:
            for opp in opponents:
                for old in ((False, True) if args.old_scorer else (False,)):
                    name = f"{layer}-{v}-{opp}{'-old' if old else ''}.json"
                    jobs.append(("score", layer, v, opp, old, args.out / name))
            if args.stats_deals > 0:
                jobs.append(("stats", layer, v, "rules", False, args.out / f"{layer}-{v}-stats.json"))
    todo = [j for j in jobs if not j[-1].exists()]
    for j in jobs:
        if j[-1].exists():
            check_result(j[-1], j, deals, args.seed_offset)
    print(f"{len(todo)} of {len(jobs)} jobs to run on {args.jobs} processes", flush=True)
    with multiprocessing.get_context("fork").Pool(args.jobs) as pool:
        for name, seconds in pool.imap_unordered(_run, todo):
            print(f"{time.strftime('%H:%M')} {name} done in {seconds:.0f}s", flush=True)
    print(report(args.out, list(layers), variants, opponents))


if __name__ == "__main__":
    main()
