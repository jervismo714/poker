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

- (done in step 2, see below) `merge.py` and `cotrain` merges held classic dicts: about 2.5 GB per million infosets, so the shared pool was capped near 4M infosets by the merge, not by training.
- Reading a classic checkpoint peaks at about 0.8 GB per million infosets in the loader child. Packed checkpoints avoid this.
- `trained.js` / advisor export still builds the per-node dense rows from a full strategy dict.

`machine.GB_PER_MILLION_INFOSETS` (the "is there enough RAM to train" gate) moved from 3.5 to 1.0 in step 1 and to 0.6 in step 2 (0.55 measured with two workers).

Not done on purpose: float32 regrets (would halve the data but break exact equality with the old code), interning histories to shrink the group names, and a shared-memory table for in-place multi-process updates (needs a fixed-capacity mmap layout).

## Step 2: merge and export on compact tables

`merge.py` and the cotrain merge now hold `NodeTable`s (base, merged result, and one input at a time) and add
`input - base` node by node with the same float operations as before, so the result is **bit-for-bit identical** to the
classic dict merge (same values, same infoset order; `tests/test_merge.py`, `tests/test_cotrain.py`). Groups are
matched by name, so inputs with different group numbering merge correctly. Inputs may be classic or packed checkpoints;
the output is classic unless `--packed` is given, so every older reader keeps working. Strategy files are streamed out.

Opt out for one release with `python -m multiway_cfr.merge ... --classic` or `python cotrain.py merge|run --classic-merge`.

Measured on a synthetic 3-player pool (2.09M infosets after merging two contributions onto a 1.98M base):

| | classic merge | compact merge |
|---|---|---|
| merge process peak (merge + write checkpoint + write strategy) | 3550 MB | **800 MB** |
| transient loader child while a classic contribution is read | none | about 1.6 GB (0.8 GB per million; exits right after) |

Tables held in steady state are about 0.12 GB per million infosets each, three of them (base, merged, input), so
about 0.37 GB per million. The transient child dominates the peak (about 1.1 GB per million for the whole machine), which is what
`machine.COMPACT_MERGE_GB_PER_MILLION` plans for: 12 GB can merge about 6.9M infosets, up from about 3.8M.
`machine.max_infosets` takes the smaller of the training and merge limits, so training no longer outgrows the merge.
Packed contributions would remove the child; that needs everyone on this version, so uploads stay classic for now.

`export.pack_table` / `export_checkpoint` build the advisor blueprint straight from a table, with no strategy dict
(output identical to the strategy-pickle export apart from `signed`, which is true because a checkpoint carries its
abstraction). `tools/sync_blueprint.py --from-checkpoint` uses it. With classic checkpoints the loader child makes this
no better than the default strategy-pickle path (about 0.8 GB per million either way), so it stays opt-in until
checkpoints are packed.
