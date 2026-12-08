"""One-command co-training: ``python cotrain.py`` (see cotrain/README.md). Needs only Python 3.10+ and git."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

from multiway_cfr.cotrain.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main(sys.argv[1:], default_workdir=HERE / ".cotrain")
