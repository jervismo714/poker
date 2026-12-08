"""Naming, packing and metadata for the files shared through the release."""

from __future__ import annotations

import json
import lzma
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BASE_RE = re.compile(r"^base-v(\d+)\.ckpt\.xz$")
CONTRIB_RE = re.compile(r"^contrib-v(\d+)-([A-Za-z0-9_]+)-(\d{8}T\d{6}Z(?:-[0-9a-f]{6})?)\.ckpt\.xz$")
STRATEGY = "strategy-latest.pkl.xz"


def base_name(version: int) -> str:
    return f"base-v{version:04d}.ckpt.xz"


BASE_META_RE = re.compile(r"^base-v(\d+)\.([0-9a-f]+)\.json$")
MAX_UNPACKED = 2**30  # real checkpoints are about 0.25 GB; anything near this would not fit a runner


def base_meta_name(version: int, merge_id: str) -> str:
    """Each merger writes its own meta (named by a random merge id); the committed checkpoint's
    ``label`` says which one is real, so two mergers can never overwrite each other's."""
    return f"base-v{version:04d}.{merge_id}.json"


def meta_name(asset_name: str) -> str:
    return asset_name.removesuffix(".ckpt.xz") + ".json"


def contrib_name(version: int, who: str, token: str = "", now: datetime | None = None) -> str:
    """``token`` makes the name unique per round, so a name that exists means *this* round is up."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    return f"contrib-v{version:04d}-{who}-{stamp}{'-' + token if token else ''}.ckpt.xz"


def clean_name(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", raw).strip("_") or "anon"


@dataclass(frozen=True)
class Contribution:
    name: str
    base_version: int
    who: str


def bases(assets: dict) -> list[int]:
    return sorted(int(m[1]) for n in assets if (m := BASE_RE.match(n)))


def contributions(assets: dict) -> list[Contribution]:
    found = [Contribution(n, int(m[1]), m[2]) for n in assets if (m := CONTRIB_RE.match(n))]
    return sorted(found, key=lambda c: (c.base_version, c.name))


def pack(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".part")
    with src.open("rb") as fin, lzma.open(tmp, "wb", preset=3) as fout:
        shutil.copyfileobj(fin, fout, 1 << 20)
    tmp.replace(dst)


def unpack(src: Path, dst: Path, limit: int = MAX_UNPACKED) -> None:
    tmp = dst.with_suffix(dst.suffix + ".part")
    written = 0
    try:
        with lzma.open(src, "rb") as fin, tmp.open("wb") as fout:
            while chunk := fin.read(1 << 20):
                written += len(chunk)
                if written > limit:
                    raise ValueError(f"{src.name} unpacks to more than {limit >> 30} GiB")
                fout.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(dst)


def write_json(data: dict, path: Path) -> Path:
    path.write_text(json.dumps(data, indent=2, sort_keys=True))
    return path
