import pytest

from worker.registry import HandlerRegistry


def test_register_and_get() -> None:
    registry = HandlerRegistry()
    handler = lambda payload: "result/key"  # noqa: E731

    registry.register("echo", handler)

    assert registry.get("echo") is handler


def test_get_returns_none_for_unknown_job_type() -> None:
    registry = HandlerRegistry()

    assert registry.get("unknown") is None


def test_register_rejects_a_duplicate_job_type() -> None:
    registry = HandlerRegistry()
    registry.register("echo", lambda payload: "a")

    with pytest.raises(ValueError, match="echo"):
        registry.register("echo", lambda payload: "b")
