"""Strength figures of the shared 3-player bot: the headline bb/100 against the rules + EV bot (see ``HEADLINE``), the older
0-100 composite index, and the separate heads-up index for Slumbot.

The headline is not an index: it is the bot's head-to-head edge, in bb/100, over the advisor's rules + EV model
(``cotrain/rulesets.py``). Everything below describes the older composite, now a secondary row.

Both are plain monotone piecewise-linear maps of bb/100, chosen so that today's bot sits in the middle of the
scale rather than against its top end.

3-player index = 0.4 * vs_tag + 0.6 * vs_anchor
    vs_tag     -150 bb/100 against 2 tight-aggressive bots -> 0, +150 -> 100 (linear, clipped)
    vs_anchor  -40 bb/100 against 2 copies of the fixed anchor version -> 0, break-even -> 50, +40 -> 100
Until an anchor result exists the anchor part counts as 50 (break-even), so when the first anchor result arrives the index
moves only by that result (0.6 * 50/40 index points per bb/100).
The index only moves up when the bot beats the rule-based bot by more *and* beats its own earlier self.

Heads-up index (Slumbot, a different, heads-up bot): -150 bb/100 -> 0, +10 -> 100 (linear, clipped).
It is shown beside the 3-player index and never mixed into it.
"""

from __future__ import annotations

HEADLINE = "vs rules + EV bot"
TAG_WEIGHT = 0.4
TAG_LOW, TAG_HIGH = -150.0, 150.0
ANCHOR_SPAN = 40.0
SLUMBOT_LOW, SLUMBOT_HIGH = -150.0, 10.0
Z95 = 1.96


def _clip(value: float) -> float:
    return min(max(value, 0.0), 100.0)


def vs_tag_points(bb: float) -> float:
    return _clip((bb - TAG_LOW) / (TAG_HIGH - TAG_LOW) * 100)


def vs_anchor_points(bb: float | None) -> float:
    return 50.0 if bb is None else _clip(50 + bb / ANCHOR_SPAN * 50)


def index(tag: float, anchor: float | None = None) -> float:
    return TAG_WEIGHT * vs_tag_points(tag) + (1 - TAG_WEIGHT) * vs_anchor_points(anchor)


def index_range(tag: float, tag_se: float, anchor: float | None = None, anchor_se: float = 0.0) -> tuple[float, float, float]:
    """(index, low, high); low and high move both results by 1.96 standard errors together (conservative)."""
    spread = anchor_se * Z95 if anchor is not None else 0.0
    low = index(tag - Z95 * tag_se, None if anchor is None else anchor - spread)
    high = index(tag + Z95 * tag_se, None if anchor is None else anchor + spread)
    return index(tag, anchor), low, high


def slumbot_points(bb: float) -> float:
    return _clip((bb - SLUMBOT_LOW) / (SLUMBOT_HIGH - SLUMBOT_LOW) * 100)


def explain() -> str:
    return (f"3-player index: {TAG_WEIGHT:.0%} against 2 tight-aggressive bots (−{-TAG_LOW:.0f} bb/100 scores 0, "
            f"+{TAG_HIGH:.0f} scores 100) plus {1 - TAG_WEIGHT:.0%} against 2 copies of an older, fixed version of "
            f"itself, the anchor (−{ANCHOR_SPAN:.0f} scores 0, break-even 50, +{ANCHOR_SPAN:.0f} scores 100). "
            "50 means break-even against both.")


def explain_headline() -> str:
    return ("Big blinds the shared bot wins per 100 hands, per seat, over the advisor's rules + EV model: one bot against two "
            "copies of the other at a 3-player table, same deals, both ways round. 0 means as good as rules + EV; above 0 means "
            "better. Only compare numbers from bots trained with the same number of workers: parallel workers seed new "
            "situations from the EV prior more than once, so a run with more workers starts from a stronger prior.")
