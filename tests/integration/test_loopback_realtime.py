"""Loopback on the monotonic clock: the same measurement path as a network transport."""

from tests.helpers import run_loopback, scenario


async def test_realtime_latency_is_close_to_the_known_delay() -> None:
    result = await run_loopback(scenario("order_status"), realtime=True)
    assert result.passed, result.failures
    latency = result.outcomes[1].latency_ms
    assert latency is not None
    assert abs(latency - 1000) < 60
