from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation.analyze import analyze, to_markdown

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('usage: python scripts/analyze_eval.py results/<run>')
    print(to_markdown(analyze(Path(sys.argv[1]))))
