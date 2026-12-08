# multiway-cfr

External-sampling MCCFR for 3-6 player no-limit Hold'em with a coarse abstraction.
Study project: benchmark against rule-based bots at a simulated table. Do not connect it to
real-money or club sites.

```
pip install -e .[dev]
pytest
python -m multiway_cfr.train --players 3 --minutes 60 --workers 4 --out blueprint3.pkl
python -m multiway_cfr.evaluate blueprint3.pkl --hands 2000
```

## Design
- `game.py`: engine for n players, 100bb stacks, equal stacks (no side pots). Actions: fold, call,
  two raise sizes (preflop 0.5/1.5 pot, postflop 0.5/1 pot), all-in when SPR <= 2. Raise caps 3/2 per street.
- `abstraction.py`: preflop 169 classes; postflop EHS bucket x draw level x board texture.
- `mccfr.py`: CFR+ flooring, linear averaging, regret-based pruning after warm-up.
- `train.py`: parallel workers with delta merging, resumable checkpoints (`.ckpt`).
- `agent.py` / `bots.py` / `evaluate.py`: play the strategy (pot-odds fallback for unseen infosets) against
  station / random / TAG / maniac bots, rotating the agent through every seat per deal.
- `merge.py`: combine checkpoints trained on different machines (see `COLLABORATE.md`).
- `cloud/run_training.sh`: one-command long training on a rented many-core VM.

## Limits
Multiway Nash equilibria are not unique and CFR has no guarantee in 3+ player games; the blueprint is a
heuristic strategy, and there is no exploitability measure. Infoset count grows quickly (millions), so
expect real memory use: roughly 5-8 KB per infoset in CPython.

## Browser export

`python -m multiway_cfr.export blueprint3.pkl[.xz] out.mwb.gz` packs the average strategy (3 players) into a gzip file of about 3 MB for the poker-advisor page; see `poker-advisor/README.md`.
