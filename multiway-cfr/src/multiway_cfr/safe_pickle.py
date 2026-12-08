"""Unpickling that cannot run code.

Checkpoints and strategies hold only dicts, lists, tuples, strings and numbers. Such a pickle
never needs to look up a class or function, so every lookup is refused: a file that tries
(the way a malicious pickle runs code) fails to load instead. Use this for any file that may
have come from another machine.
"""

from __future__ import annotations

import io
import pickle


class _Plain(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        raise pickle.UnpicklingError(f"refusing to load {module}.{name}: checkpoints hold plain data only")


def loads(data: bytes):
    return _Plain(io.BytesIO(data)).load()
