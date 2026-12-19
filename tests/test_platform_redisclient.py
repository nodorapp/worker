from unittest.mock import MagicMock, patch

import pytest
import redis as redis_lib

from worker.platform.redisclient import new


def test_new_returns_client_when_ping_succeeds() -> None:
    fake_client = MagicMock()
    fake_client.ping.return_value = True

    with patch.object(redis_lib.Redis, "from_url", return_value=fake_client):
        client = new("redis://localhost:6379")

    assert client is fake_client
    fake_client.ping.assert_called_once()


def test_new_raises_connection_error_when_ping_fails() -> None:
    fake_client = MagicMock()
    fake_client.ping.side_effect = redis_lib.ConnectionError("refused")

    with patch.object(redis_lib.Redis, "from_url", return_value=fake_client):
        with pytest.raises(ConnectionError, match="pinging redis"):
            new("redis://localhost:6379")

    fake_client.close.assert_called_once()
