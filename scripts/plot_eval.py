"""Re-draw the comparison charts for a run directory (results/<run>/charts/*.png).

    python scripts/plot_eval.py results/20261119_101500_bursty

run_eval.py draws them automatically at the end of a run; use this after re-analyzing
or changing the chart style.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation.compare_charts import render  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for f in render(Path(sys.argv[1])):
        print(f"saved {f}")
