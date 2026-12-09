# Training together on two computers

> Easier route: `python cotrain.py` does all of this through GitHub, see `cotrain/README.md`. The manual steps below still work.

Each machine trains on its own, starting from the **same shared checkpoint**, then the
results are merged so neither side's work is lost. The checkpoint format is unchanged
(two optional extra keys that older code ignores), so a training run that is already
going is not affected.

Rhythm: train a few hours each, merge, both **restart from the merged file**, repeat.

## One-time setup (friend)

The repo is private: Jervis must add the friend as a collaborator first, and the friend signs in
to GitHub (or uses a token) when cloning. Python **3.10 or newer** is required.

**macOS**: the built-in `python3` is 3.9, which is too old. Install a newer one with
`brew install python@3.12` (or from python.org) and check `python3 --version`. The first `git`
command may offer to install the Xcode command-line tools; accept.
```
git clone https://github.com/jervismo714/poker && cd poker/multiway-cfr
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" && pytest -q
```
(The quotes matter: zsh, the macOS default shell, fails on `.[dev]` without them.)

**Linux (Ubuntu/Debian)**: `sudo apt update && sudo apt install -y git python3-venv python3-pip`, then
the same four commands as macOS.

**Windows**: training needs `fork`, so use WSL2.
1. In PowerShell (admin): `wsl --install`, reboot, open "Ubuntu" and create a user.
2. In Ubuntu: `sudo apt update && sudo apt install -y git python3-venv python3-pip`, then the four
   commands above. Work in the Linux home folder (`~`), not `/mnt/c`, which is much slower.
3. Moving files in and out of WSL: a cloud-drive download lands in Windows, so copy it in with
   `cp /mnt/c/Users/<you>/Downloads/base.ckpt ~/poker/multiway-cfr/`. To upload a result, run
   `explorer.exe .` in the folder (it opens in Windows Explorer) and use the drive from there.
4. By default WSL2 only gets about half the PC's RAM. Put `[wsl2]`, `memory=24GB` and
   `processors=12` on separate lines in `%UserProfile%\.wslconfig`, then run `wsl --shutdown`.

## Workers, memory, keeping the PC awake
- `--workers` = physical cores minus 1 or 2.
- Training: about 1 GB per million infosets (see `docs/compact-storage.md`; older versions needed 3-4 GB),
  with a short peak while a classic checkpoint is read.
  Keep 6 GB free at the current size. It stops itself at `--max-infosets` (default 3,000,000);
  raise that only if you have the RAM.
- **Merging** needs about 2.5 GB per million infosets. Do not merge on a small machine (such as the
  MacBook Air) while training is running on it; stop training first, or merge on the bigger PC.
- Keep the machine awake during long runs: `caffeinate -i` before the command on macOS, and set
  "never sleep when plugged in" in Windows power settings.

## A round of collaboration
1. **Share a base.** Jervis uploads the current `.ckpt` (rename it `base.ckpt`) to a shared drive.
   Both download it and keep an untouched copy of `base.ckpt`.
2. **Each trains from a copy** (never on `base.ckpt` itself):
   ```
   cp base.ckpt mine.ckpt
   python -m multiway_cfr.train --players 3 --minutes 180 --workers 6 --out mine.pkl --checkpoint mine.ckpt
   ```
   The seed is random by default, so the two machines sample different hands. It saves every few
   minutes and resumes if you stop it and run the same command again.
3. **Friend uploads** `mine.ckpt` as `friend.ckpt`. Jervis keeps their own as `jervis.ckpt`.
4. **Merge** on either machine (inputs are never modified):
   ```
   python -m multiway_cfr.merge jervis.ckpt friend.ckpt --base base.ckpt --out merged.ckpt --strategy-out merged.pkl
   ```
   It refuses, and says why, if the same file is given twice, the game config or card abstraction
   differs, a file does not contain everything in `base.ckpt`, or a file was trained from a
   different (older) base than the one you passed.
5. **Restart from the merged file.** Stop any training that is still running, then both
   machines use `merged.ckpt` as the new `base.ckpt` and start the next round at step 2. Never keep
   training an old checkpoint after a merge: its work is already inside `merged.ckpt`, and merging
   it again would count that work twice.
6. **Check strength**: `python -m multiway_cfr.evaluate merged.pkl --hands 1000`.

## Notes
- Files are big (150+ MB). A cloud drive or a zip is fine; the repo ignores `*.ckpt` and `*.pkl`.
- Only `.ckpt` files can be merged; the `.pkl` strategy files cannot.
- A run started with code from before this tool existed carries no record of its base, so the
  stale-base check cannot protect it. Follow step 5 and restart from the merged file with current code.
- Without `--base` the merge averages instead of adding, which is safe but wastes some work.
- Look at a file any time with `python -m multiway_cfr.merge --info file.ckpt`.
- Only for study and benchmarking; never connect the bot to real-money or club sites.
