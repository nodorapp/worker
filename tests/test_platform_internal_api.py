from unittest.mock import MagicMock, patch

from worker.platform.internal_api import InternalAPIClient


def test_complete_posts_the_result_object_key() -> None:
    client = InternalAPIClient("http://api.internal:8080", "shh")
    fake_response = MagicMock(status_code=200)

    with patch("worker.platform.internal_api.requests.post", return_value=fake_response) as post:
        client.complete("job-1", "jobs/job-1/result.pdf")

    post.assert_called_once_with(
        "http://api.internal:8080/internal/jobs/job-1/complete",
        json={"result_object_key": "jobs/job-1/result.pdf"},
        headers={"X-Internal-Secret": "shh"},
        timeout=10.0,
    )
    fake_response.raise_for_status.assert_called_once()


def test_fail_posts_the_error_message() -> None:
    client = InternalAPIClient("http://api.internal:8080", "shh")
    fake_response = MagicMock(status_code=200)

    with patch("worker.platform.internal_api.requests.post", return_value=fake_response) as post:
        client.fail("job-1", "boom")

    post.assert_called_once_with(
        "http://api.internal:8080/internal/jobs/job-1/fail",
        json={"error_message": "boom"},
        headers={"X-Internal-Secret": "shh"},
        timeout=10.0,
    )
    fake_response.raise_for_status.assert_called_once()


def test_base_url_trailing_slash_is_stripped() -> None:
    client = InternalAPIClient("http://api.internal:8080/", "shh")
    fake_response = MagicMock(status_code=200)

    with patch("worker.platform.internal_api.requests.post", return_value=fake_response) as post:
        client.complete("job-1", "key")

    assert post.call_args[0][0] == "http://api.internal:8080/internal/jobs/job-1/complete"
