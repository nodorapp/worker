"""DigitalOcean Spaces client (ADR-0008), the same S3-compatible bucket
nodora/api already uses.

Unlike the Go backend — which only ever presigns PUT/GET URLs for web and
mobile clients that hold no credentials — this worker holds the Spaces
key/secret directly and uploads a job's result object itself (ADR-0044):
there is no third party here for a presigned URL to protect against.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import boto3

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


def new_client(key: str, secret: str, region: str) -> S3Client:
    """Builds an S3-compatible client against a region's Spaces endpoint
    (https://<region>.digitaloceanspaces.com), the same endpoint shape
    internal/platform/storage.New builds on the Go side.
    """
    return boto3.client(
        "s3",
        endpoint_url=f"https://{region}.digitaloceanspaces.com",
        aws_access_key_id=key,
        aws_secret_access_key=secret,
        region_name=region,
    )


def upload_object(client: S3Client, bucket: str, key: str, body: bytes, content_type: str) -> None:
    """Uploads a job result (a generated PDF/image) to `key` in `bucket`."""
    client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)


def download_object(client: S3Client, bucket: str, key: str) -> bytes:
    """Fetches an existing object's bytes directly, using this worker's own
    Spaces credentials — e.g. embedding an observation's photo into a PDF
    export, where there's no third party to protect with a presigned URL.
    """
    return client.get_object(Bucket=bucket, Key=key)["Body"].read()
