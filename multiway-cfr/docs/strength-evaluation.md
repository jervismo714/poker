# Strength evaluation (equity, best attacker, off-tree sizes)

Scoring of a shared version (`cotrain stats`, `cotrain champion`) now has three additions. All scores are bb/100 of the version being scored.

1. **All-in equity.** A hand that ends all-in before the river is settled by the average share of the pot over unseen board completions (`evaluate.final_utilities`, 32 samples by default; exact when one card is missing), not by the board that fell. In a 2,000-deal test against a maniac table the standard error fell from 65 to 55 bb/100. Fold-outs and river showdowns are unchanged.
2. **Best attacker** (`adversaries.train_attacker`). External-sampling CFR for one seat while the other seats play the scored strategy; `ATTACK_ITERATIONS` (30,000 traversals, a few minutes) per version. The attacker plays greedily (largest regret per infoset), not the CFR average, which lost to its own target at this budget. The result is a lower bound on exploitability. The row `vs best attacker` is the version's own result against the attacker (the attacker's gain divided by players-1, negated), so it is normally negative. The attacker is scored on different deals than it trained on.
3. **Off-tree sizers** (`adversaries.sizer`). Bots that raise to 0.3x, 1x, 3x pot preflop and 1/3, 2/3, 1.5x, 2x pot postflop. The scored bot reasons in its own abstract game; each real raise is mapped to the nearest known size by ratio (`translate`). This is the plain nearest-size mapping; the planned pseudo-harmonic mapping should be compared against it with this table.

## Gate
`champion.composite_ev` = 0.5 field + 0.25 off-tree + 0.25 vs-attacker (parts that were skipped are dropped and weights renormalised). A candidate needs the head-to-head win and a composite not clearly below the champion's. A champion saved before this change has no composite, so it is compared on field EV (the candidate's own field result) once, then replaced. Changing `ATTACK_ITERATIONS` makes old composites incomparable.

The index (`strength_index.py`) is unchanged; the dashboard used to show the two new scores as separate tiles and rows (the self-play index is no longer on the page). Old history values were measured on the actual board, so the first equity-scored version may step slightly (same expectation, less noise).
