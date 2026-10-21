"""The AGENT-12 latency probe itself, run offline with the scripted provider."""

from __future__ import annotations

import pytest

from tests.perf.latency import latency_database_url, measure, percentile


def test_percentile_is_nearest_rank() -> None:
    values = [float(v) for v in range(1, 21)]  # 1..20
    assert percentile(values, 50) == 10.0
    assert percentile(values, 95) == 19.0
    assert percentile([4.0], 95) == 4.0
    with pytest.raises(ValueError):
        percentile([], 95)


@pytest.mark.postgres
def test_the_probe_times_every_turn_and_checks_the_reference_net() -> None:
    report = measure(latency_database_url(), ["E-001", "E-004"])

    assert report.provider == "scripted"
    assert report.turns == 6
    assert [s.status for s in report.samples] == [200] * 6
    assert report.fallback_turns == 0
    assert report.reply_turns == 6
    assert report.reply_p95_seconds == report.p95_seconds
    assert report.reference_nets_reached == {"E-001": True, "E-004": True}
    assert 0 < report.p50_seconds <= report.p95_seconds <= report.max_seconds
