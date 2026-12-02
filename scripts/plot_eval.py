from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation.compare_charts import render

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('usage: python scripts/plot_eval.py results/<run>')
    for f in render(Path(sys.argv[1])):
        print(f"saved {f}")
