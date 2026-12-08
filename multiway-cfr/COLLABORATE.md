# Training together on two computers

Each machine trains on its own, starting from the **same shared checkpoint**, then the
two results are merged so neither side's work is lost. Nothing here changes the checkpoint
format, so an already-running training run is not affected.

Rhythm: train a few hours each, merge, both resume from the merged file, repeat.

## One-time setup (friend)

**macOS / Linux**
```
git clone https://github.com/jervismo714/poker && cd poker/multiway-cfr
python3 -m venv .venv && source .venv/bin/activate
pip install -e .[dev] && pytest -q
```

**Windows**: training needs `fork`, so use WSL2. In PowerShell (admin) run `wsl --install`,
reboot, open "Ubuntu", then run the Linux commands above. Work inside the Linux home folder
(`~`), not `/mnt/c`, which is much slower. By default WSL2 only gets about half the PC's RAM;
raise it by putting `[wsl2]` / `memory=24GB` / `processors=12` in `%UserProfile%\.wslconfig`
and running `wsl --shutdown`.

## Picking a worker count and checking memory
- `--workers` = physical cores minus 1 or 2 (leave some for the OS).
- Memory: about 5-8 GB per 2 million infosets, plus a short peak while workers report back.
  Keep 16 GB free for the current size; the table grows slowly with training time.
- Training stops itself at `--max-infosets` (default 3,000,000) to protect memory. Raise it only
  if you have the RAM.

## A round of collaboration
1. **Share a base.** Jervis uploads `blueprint3.ckpt` (rename it `base.ckpt`) to a shared cloud
   drive. Both download it and **keep an untouched copy of `base.ckpt`**.
2. **Each trains from a copy** (do not train on `base.ckpt` itself):
   ```
   cp base.ckpt mine.ckpt
   python -m multiway_cfr.train --players 3 --minutes 180 --workers 6 --out mine.pkl --checkpoint mine.ckpt
   ```
   The seed is random by default, so the two machines sample different hands. It saves every few
   minutes and resumes if you stop it and run the same command again.
3. **Friend uploads** `mine.ckpt` (as `friend.ckpt`). Jervis keeps his own as `jervis.ckpt`.
4. **Merge** on either machine (inputs are never modified):
   ```
   python -m multiway_cfr.merge jervis.ckpt friend.ckpt --base base.ckpt --out merged.ckpt --strategy-out merged.pkl
   ```
   It refuses to merge if the game config or card abstraction differs, or if a file does not
   descend from `base.ckpt`, and tells you why.
5. **Start the next round**: upload `merged.ckpt`, both download it, it becomes the new `base.ckpt`,
   and go back to step 2.
6. **Check strength**: `python -m multiway_cfr.evaluate merged.pkl --hands 1000`.

Notes
- Files are big (150+ MB). A cloud drive or a zip is fine; the repo ignores `*.ckpt` and `*.pkl`.
- Only the `.ckpt` files can be merged; the `.pkl` strategy files cannot.
- Merging with `--base` adds both machines' new work. Without `--base` it averages, which is safe
  but throws away some of it.
- Look at a file any time with `python -m multiway_cfr.merge --info file.ckpt`.
- Only for study and benchmarking; never connect the bot to real-money or club sites.
