"""Frame URLs: presigned HTTPS by default, s3:// on request. No AWS calls."""

from unittest.mock import MagicMock, patch

from andaazai.agents.prompts import SYNTHESIS_SYSTEM_PROMPT, VISION_INSPECTION_SYSTEM_PROMPT
from andaazai.aws.s3 import S3Storage
from andaazai.config import Settings


def make_storage(**overrides: object) -> tuple[S3Storage, MagicMock]:
    cfg = Settings(_env_file=None, s3_bucket_name="bkt", **overrides)
    with patch("andaazai.aws.s3.boto3.client") as client:
        storage = S3Storage(cfg)
    return storage, client.return_value


def test_presigned_is_the_default() -> None:
    storage, client = make_storage()
    client.generate_presigned_url.return_value = "https://bkt.s3.amazonaws.com/k?X-Amz-Signature=1"
    assert storage.url_for("jobs/j/checkpoints/a.jpg").startswith("https://")
    client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={"Bucket": "bkt", "Key": "jobs/j/checkpoints/a.jpg"},
        ExpiresIn=3600,
    )


def test_expiry_is_configurable() -> None:
    storage, client = make_storage(presign_expiry_sec=900)
    storage.url_for("k")
    assert client.generate_presigned_url.call_args.kwargs["ExpiresIn"] == 900


def test_s3_mode_returns_uri_without_presigning() -> None:
    storage, client = make_storage(frame_url_mode="s3")
    assert storage.url_for("jobs/j/a.jpg") == "s3://bkt/jobs/j/a.jpg"
    client.generate_presigned_url.assert_not_called()


def test_prompts_keep_neighbouring_items_apart() -> None:
    vision = VISION_INSPECTION_SYSTEM_PROMPT.lower()
    synthesis = SYNTHESIS_SYSTEM_PROMPT.lower()
    assert "one ingredient" in vision and "neighbouring" in vision
    assert "one evidence item" in synthesis and "confidence" in synthesis
