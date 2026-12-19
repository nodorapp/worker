import pytest

from worker.config import ConfigError, load

REQUIRED_VARS = {
    "REDIS_URL": "redis://localhost:6379",
    "SPACES_KEY": "key",
    "SPACES_SECRET": "secret",
    "SPACES_BUCKET": "bucket",
    "SPACES_REGION": "nyc3",
    "INTERNAL_API_BASE_URL": "http://api.internal:8080",
    "INTERNAL_API_SECRET": "shh",
}


def _set_all(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED_VARS.items():
        monkeypatch.setenv(name, value)


def test_load_reads_every_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_all(monkeypatch)

    cfg = load()

    assert cfg.redis_url == "redis://localhost:6379"
    assert cfg.spaces_key == "key"
    assert cfg.spaces_secret == "secret"
    assert cfg.spaces_bucket == "bucket"
    assert cfg.spaces_region == "nyc3"
    assert cfg.internal_api_base_url == "http://api.internal:8080"
    assert cfg.internal_api_secret == "shh"


@pytest.mark.parametrize("missing", REQUIRED_VARS.keys())
def test_load_fails_fast_when_a_variable_is_missing(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    _set_all(monkeypatch)
    monkeypatch.delenv(missing)

    with pytest.raises(ConfigError, match=missing):
        load()
