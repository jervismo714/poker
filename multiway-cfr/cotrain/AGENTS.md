# multiway-cfr/cotrain

Co-training: everyone trains from the shared base, uploads a contribution, a merge builds the next base. Entrypoint `../cotrain.py`; docs in `README.md`.

- Data lives as assets of the GitHub release tagged `cotrain-data` (`base-vNNNN`, `contrib-...`). Never commit checkpoints to git or use LFS.
- Read every downloaded checkpoint with `multiway_cfr.safe_pickle` only. No `pickle.load`, no unpickler that resolves classes. Verify downloads against GitHub's SHA-256.
- Merge is race-safe: contributions are never modified in place; an unmergeable one is renamed `rejected-...` or `orphan-...` so it cannot block others; older bases are pruned (`KEEP_BASES` in `workflow.py`); the `cotrain-merge` workflow runs under a single `concurrency` group. Preserve all of this.
- Merge refuses mismatched game rules or abstraction signature; never weaken that check.
- Contribution files carry a random id, not a user name or email.
- Tests: `python -m pytest tests/test_cotrain.py tests/test_merge.py` from `multiway-cfr/`.
