from unittest.mock import MagicMock, patch

from worker.platform.storage import new_client, upload_object


def test_new_client_targets_the_region_spaces_endpoint() -> None:
    with patch("worker.platform.storage.boto3.client") as mock_boto_client:
        new_client("key", "secret", "nyc3")

    mock_boto_client.assert_called_once_with(
        "s3",
        endpoint_url="https://nyc3.digitaloceanspaces.com",
        aws_access_key_id="key",
        aws_secret_access_key="secret",
        region_name="nyc3",
    )


def test_upload_object_puts_the_result_object() -> None:
    fake_client = MagicMock()

    upload_object(fake_client, "my-bucket", "jobs/result.pdf", b"%PDF-1.4", "application/pdf")

    fake_client.put_object.assert_called_once_with(
        Bucket="my-bucket",
        Key="jobs/result.pdf",
        Body=b"%PDF-1.4",
        ContentType="application/pdf",
    )
