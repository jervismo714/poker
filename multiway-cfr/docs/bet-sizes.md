# Bet-size menus

`python -m multiway_cfr.train --bet-sizes wide` trains with four bet sizes after the flop, about a third, two
thirds, the pot and one and a half pots (labels `t`, `w`, `p`, `o`), instead of half the pot and the pot (`h`,
`p`). Preflop sizes and raise caps stay the same. `--bet-sizes default` (the default) is the old tree.

## It is a new game

The infoset keys hold the betting history, so a strategy trained with one menu has no rows for the other menu's
spots. That means:

- Train a wide bot into a fresh `--out`/`--checkpoint`. Resuming a checkpoint trained with another menu stops
  with an error instead of mixing two trees in one table.
- A strategy file records its sizes in its `cfg`, and everything that loads it plays with those sizes: the
  hybrid, the exploit trainer (it takes the menu from `--champion`) and the advisor (`trained.js` reads the sizes
  from the file). So a wide 3-max champion gives a wide 9-max exploit run with no other change, but the exploit
  run starts over: its learned rows belong to the old tree.
- The EV warm start (`--warm-start`) is built for one menu and is not applied to another.
- Off-tree tests (`adversaries.offtree_config`) skip off-tree labels the menu already has.
- Opponent bets that are not in the tree are already read with pseudo-harmonic mapping (between the two nearest
  tree sizes, at random with pseudo-harmonic weights): `adversaries.translate` in the off-tree tests and
  `translateRaise` in the advisor. A wider menu just gives that mapping closer neighbours.

## Cost

Measured locally, 3 players, 2 workers, 4 minutes each, run side by side:

| | default | wide |
|---|---|---|
| traversals | 28,100 | 18,600 (in 4.4 min) |
| infosets | 1.30 M | 3.04 M |
| largest process | 299 MB | 631 MB |

The wide tree grows about 2.3 times faster in infosets, takes about twice the memory per infoset count reached,
and runs about 60% as many traversals a minute. It reached the default `--max-infosets` (3 M) after 4.4 minutes
and stopped, so a wide run needs a higher limit: at about 210 MB per million infosets per process, 8 M infosets is
about 1.7 GB per process. On the 12 GB training VM that fits beside the exploit trainers, but it needs watching.

A wide champion needs a full retrain, which on the VM takes days, and the exploit runs restart after it. It pays
off only if the bot's play is limited by having two sizes; test that with the off-tree adversaries first.

## The 3bb open (`open_bb`)

Every first-in raise opens to `Config.open_bb` big blinds (3 by default) plus one per limper, from any seat: the
first preflop size ("s") stands for that open when nobody has raised yet, and is half the pot as before for every
re-raise. Before this the open was half the pot, 2.25bb, while people open to about 3bb.

It changes the tree but not its shape: infoset keys hold action labels, not chips, so a strategy trained with the
2.25bb open still has a row for about 98% of its decisions at the 3bb table (the rest play the equity fallback).
Strategy files from before have no `open_bb` and are played at 3bb; `size_menu` reads a missing `open_bb` as the old
pot-share open, so `train.py` does not resume an old checkpoint into the new tree. Exploit runs record `open_bb` in
their settings, so the first run after this starts a new run (`開局 3bb` on the dashboard). `Config(open_bb=0)` is the
old tree.
