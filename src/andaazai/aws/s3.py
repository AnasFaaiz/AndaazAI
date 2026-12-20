"""Amazon S3 storage helpers for videos, filmstrips, checkpoints, and recipe.json."""

from pathlib import Path

import boto3
from botocore.config import Config

from andaazai.config import Settings


class S3Storage:
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.s3_bucket_name
        self.frame_url_mode = settings.frame_url_mode
        self.presign_expiry_sec = settings.presign_expiry_sec
        # SigV4 + the regional endpoint so presigned links work outside us-east-1.
        self.client = boto3.client(
            "s3",
            region_name=settings.aws_region,
            config=Config(
                signature_version="s3v4",
                # boto3 backs off and retries throttling and connection errors by itself.
                retries={"max_attempts": 5, "mode": "standard"},
                connect_timeout=10,
                read_timeout=60,
            ),
        )

    def upload_file(self, local_path: Path, s3_key: str, content_type: str | None = None) -> str:
        """Upload a local file to S3 and return its s3:// URI."""
        extra_args = {"ContentType": content_type} if content_type else None
        self.client.upload_file(
            Filename=str(local_path),
            Bucket=self.bucket,
            Key=s3_key,
            ExtraArgs=extra_args,
        )
        return f"s3://{self.bucket}/{s3_key}"

    def upload_json(self, json_str: str, s3_key: str) -> str:
        """Upload a JSON string directly to S3 and return its s3:// URI."""
        self.client.put_object(
            Bucket=self.bucket,
            Key=s3_key,
            Body=json_str.encode("utf-8"),
            ContentType="application/json",
        )
        return f"s3://{self.bucket}/{s3_key}"

    def url_for(self, s3_key: str) -> str:
        """Return the URL to publish for an object: presigned HTTPS or its s3:// URI."""
        if self.frame_url_mode == "s3":
            return f"s3://{self.bucket}/{s3_key}"
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": s3_key},
            ExpiresIn=self.presign_expiry_sec,
        )

    def read_text(self, s3_key: str) -> str:
        """Read an S3 object and return its body decoded as UTF-8 text."""
        obj = self.client.get_object(Bucket=self.bucket, Key=s3_key)
        return obj["Body"].read().decode("utf-8")

    def download_file(self, s3_key: str, local_path: Path) -> Path:
        """Download an S3 object to a local path."""
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self.client.download_file(self.bucket, s3_key, str(local_path))
        return local_path
