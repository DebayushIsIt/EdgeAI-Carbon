from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation.analyze import analyze, to_markdown
from evaluation.compare_charts import render
from evaluation.runner import run
from evaluation.workload import PROFILES, generate
from scheduler.policies import POLICIES


def main() -> None:
    ap = argparse.ArgumentParser(description='Run the policy comparison against a running scheduler, then summarize.')
    ap.add_argument("--scheduler", default="http://127.0.0.1:8080")
    ap.add_argument("--profile", default="bursty", choices=sorted(PROFILES))
    ap.add_argument("--policies", default=",".join(POLICIES))
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--cooldown", type=float, default=20, help="seconds between policy runs")
    ap.add_argument("--image", type=Path, default=ROOT / "tests" / "fixtures" / "sample.jpg")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--note", default="")
    ap.add_argument("--dry-run", action="store_true", help="print the workload and planned duration only")
    a = ap.parse_args()

    profile = PROFILES[a.profile]
    policies = [p.strip() for p in a.policies.split(",") if p.strip()]
    bad = [p for p in policies if p not in POLICIES]
    if bad:
        sys.exit(f"unknown policies {bad}; known: {', '.join(POLICIES)}")
    n = [len(generate(profile, a.seed + r)) for r in range(a.repeats)]
    minutes = a.repeats * len(policies) * (profile.duration_s + a.cooldown) / 60
    print(f"profile {profile.name}: {profile.duration_s:.0f} s, ~{profile.expected_requests():.0f} requests "
          f"(seeded: {n}), {len(policies)} policies x {a.repeats} repeats -> about {minutes:.0f} min")
    if a.dry_run:
        return
    out = a.out or ROOT / "results" / f"{datetime.now():%Y%m%d_%H%M%S}_{profile.name}"
    asyncio.run(run(base_url=a.scheduler, profile=profile, policies=policies, repeats=a.repeats,
                    seed=a.seed, cooldown_s=a.cooldown, image=a.image.read_bytes(),
                    out_dir=out, note=a.note))
    summary = analyze(out)
    charts = render(out, summary)
    print()
    print(to_markdown(summary))
    print(f"charts: {', '.join(c.name for c in charts)}")
    print(f"saved {out.relative_to(ROOT) if out.resolve().is_relative_to(ROOT) else out}")


if __name__ == "__main__":
    main()
