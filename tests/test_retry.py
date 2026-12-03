import pytest

from app.retry import call_with_retries, is_transient


class ApiError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


def flaky(failures, code=503):
    state = {"calls": 0}

    def fn():
        state["calls"] += 1
        if state["calls"] <= failures:
            raise ApiError(code)
        return "ok"

    return fn, state


def test_transient_errors_are_retried_with_growing_delays():
    fn, state = flaky(2)
    waits = []
    assert call_with_retries(fn, sleep=waits.append, base_delay=1.0) == "ok"
    assert state["calls"] == 3 and waits == [1.0, 2.0]


def test_gives_up_after_the_last_attempt():
    fn, state = flaky(10, code=429)
    with pytest.raises(ApiError):
        call_with_retries(fn, attempts=3, sleep=lambda _: None)
    assert state["calls"] == 3


def test_permanent_errors_are_not_retried():
    fn, state = flaky(5, code=400)
    with pytest.raises(ApiError):
        call_with_retries(fn, sleep=lambda _: None)
    assert state["calls"] == 1


def test_is_transient_recognises_codes_and_provider_words():
    assert is_transient(ApiError(503)) and is_transient(ApiError(429))
    assert not is_transient(ApiError(404))
    assert is_transient(Exception("429 RESOURCE_EXHAUSTED quota"))
    assert not is_transient(Exception("invalid api key"))
