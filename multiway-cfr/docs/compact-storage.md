# Compact infoset storage

Step 1 of the compact-storage work (RAM per infoset was the blocker for 6-max).
Infosets now live in flat arrays (`src/multiway_cfr/table.py`) instead of one Python object with two lists each.

## Layout

- Legacy key `"<seat>:<bucket>:<history>"` = group `"<seat>:<history>"` + bucket. Groups are numbered once; their action count is stored once.
- A node is the int `group_id << 12 | bucket`. A hash table in two arrays (int64 node ids, uint32 offsets, load factor under 0.6) finds its offset.
- `regret` and `strat` are float64 buffers, all nodes back to back. Results are bit-for-bit identical to the old layout (`tests/test_table.py` trains both from one seed and compares).
- Workers record pre-update values in flat buffers (`Changes`), and send back bytes, not per-infoset objects. Forked workers share the big arrays copy-on-write because reference counting never touches them.
- `NodeTable` is still a mapping over the legacy key strings (`table[key].regret_sum`), so merge, export, advisor and dashboard code is unchanged.

## Files and compatibility

- Default checkpoints are written in the **classic layout**, streamed in chunks so saving needs no big temporary dict. Every older reader, the cotrain release assets and `merge.py` keep working. Bytes and xz size match the old writer (63 MB and 11 MB at 855k infosets).
- `--packed-checkpoint` writes the compact layout (`nodes` is a few byte strings). `merge.load_raw` and `train.read_checkpoint` read both. Older code cannot read it, so do not use it for shared cotrain runs until everyone is updated.
- Resuming from a classic checkpoint converts it in a short-lived child process, so the training process never keeps the memory the temporary objects used (Python does not hand it back).
- Abstraction signature and game rules are unchanged; no existing checkpoint is invalidated.

## Measurements (4-core, 15 GB Linux box, 1 worker unless noted)

| | before | after |
|---|---|---|
| RAM per infoset, 3 players (855k infosets) | 414 B | **98 B** |
| RAM per infoset, 6 players (1.3M infosets) | 388 B | **152 B** |
| Iterations per second, 3 players | 116 | 119 |
| Iterations per second, 6 players | 75 | 76 |
| Save a checkpoint (855k infosets, classic layout) | 4.9 s, peak 726 MB | 1.3 s, peak 104 MB |
| Process size after resuming from a classic checkpoint (855k) | 515 MB | 118 MB (loader child peaks at 655 MB, then exits) |
| `--workers 2` run resumed from 855k infosets, peak total PSS | 4233 MB | **608 MB** |

The 4233 MB row is about 3.7 KB per infoset, which matches the "about 4 KB" derived from the 2.7M-situation ceiling. Most of it was not the table: each worker kept a Python copy of every infoset it touched, and the parent held the returned deltas as objects. Both are flat arrays now.

Table micro-benchmark (3.8M infosets, 668k groups): 101 B per infoset, 1.4 µs per lookup (a `dict` with string keys is 0.6 µs), which is invisible next to the game logic (iteration speed above is unchanged). Rebuilding the hash on load takes about 1.7 s per million infosets.

## Projected capacity on the 12 GB Oracle box

Steady training memory is about 0.1 to 0.15 KB per infoset for the table plus small per-round worker buffers, so the table is no longer the limit:

- 3 players: about 98 B, so 10 GB of tables would hold roughly 100M infosets.
- 6 players: about 152 B, so roughly 65M infosets (the 40M target in `6max-plan.md` needs about 6 GB).

Those figures are for training only. What still scales badly (step 2, not in this change):

- `merge.py` and `cotrain` merges hold classic dicts: about 2.5 GB per million infosets, so the shared pool is still capped near 4M infosets by the merge, not by training.
- Reading a classic checkpoint peaks at about 0.8 GB per million infosets in the loader child. Packed checkpoints avoid this.
- `trained.js` / advisor export still builds the per-node dense rows from a full strategy dict.

`machine.GB_PER_MILLION_INFOSETS` (the "is there enough RAM to train" gate) moved from 3.5 to 1.0 accordingly.

Not done on purpose: float32 regrets (would halve the data but break exact equality with the old code), interning histories to shrink the group names, and a shared-memory table for in-place multi-process updates (needs a fixed-capacity mmap layout).
