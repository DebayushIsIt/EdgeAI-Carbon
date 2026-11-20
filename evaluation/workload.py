from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Burst:
    start_s: float
    duration_s: float
    rate_per_s: float


@dataclass(frozen=True)
class Profile:
    name: str
    duration_s: float
    base_rate_per_s: float
    bursts: tuple[Burst, ...] = ()
    limits_ms: dict[float, float] = field(default_factory=lambda: {250: 0.2, 1000: 0.6, 3000: 0.2})
    models: dict[str, float] = field(default_factory=lambda: {"mobilenetv2": 1.0})

    def rate_at(self, t: float) -> float:
        return self.base_rate_per_s + sum(b.rate_per_s for b in self.bursts
                                          if b.start_s <= t < b.start_s + b.duration_s)

    def max_rate(self) -> float:
        return self.base_rate_per_s + sum(b.rate_per_s for b in self.bursts)

    def expected_requests(self) -> float:
        return (self.base_rate_per_s * self.duration_s
                + sum(b.rate_per_s * min(b.duration_s, max(0.0, self.duration_s - b.start_s))
                      for b in self.bursts))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["limits_ms"] = {str(k): v for k, v in self.limits_ms.items()}
        return d


@dataclass(frozen=True)
class Request:
    t_s: float
    model: str
    limit_ms: float


PROFILES = {
    "smoke": Profile("smoke", duration_s=20, base_rate_per_s=0.5,
                     bursts=(Burst(10, 3, 4.0),)),
    "quiet": Profile("quiet", duration_s=120, base_rate_per_s=0.5),
    "bursty": Profile("bursty", duration_s=180, base_rate_per_s=0.5,
                      bursts=(Burst(40, 10, 4.0), Burst(110, 10, 4.0))),
    "heavy": Profile("heavy", duration_s=180, base_rate_per_s=2.0,
                     bursts=(Burst(60, 20, 6.0),)),
}


def _draw(rng: random.Random, shares: dict):
    keys = list(shares)
    return rng.choices(keys, weights=[shares[k] for k in keys])[0]


def generate(profile: Profile, seed: int) -> list[Request]:
    rng = random.Random(seed)
    lam_max = profile.max_rate()
    if lam_max <= 0:
        return []
    out, t = [], 0.0
    while True:
        t += rng.expovariate(lam_max)
        if t >= profile.duration_s:
            break
        if rng.random() * lam_max <= profile.rate_at(t):
            out.append(Request(round(t, 4), _draw(rng, profile.models),
                               float(_draw(rng, profile.limits_ms))))
    return out
