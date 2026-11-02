from datetime import datetime, timedelta, timezone

import pytest

from graig_governance import Governor, Rule, Tier


class FakeClock:
    def __init__(self) -> None:
        self.t = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kwargs: float) -> None:
        self.t += timedelta(**kwargs)


RULES = (
    Rule("read.*", Tier.AUTO, "no side effects"),
    Rule("social.post*", Tier.NOTIFY, "public but reversible"),
    Rule("payment.*", Tier.APPROVE, "moves money"),
    Rule("secrets.*", Tier.BLOCK, "never"),
)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def gov(clock: FakeClock):
    g = Governor(rules=RULES, clock=clock)
    yield g
    g.close()
