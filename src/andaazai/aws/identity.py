"""Who am I? Resolve the AWS identity before spending money, so the wrong account fails fast."""

from dataclasses import dataclass

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from andaazai.config import Settings


class AwsCredentialsError(RuntimeError):
    """AWS credentials are missing, invalid, or the identity call failed."""


@dataclass(frozen=True)
class AwsIdentity:
    account: str
    arn: str


def get_identity(settings: Settings, client=None) -> AwsIdentity:
    """Return the caller's account ID and ARN via STS (a free, read-only call)."""
    client = client or boto3.client("sts", region_name=settings.aws_region)
    try:
        resp = client.get_caller_identity()
    except (BotoCoreError, ClientError) as exc:
        raise AwsCredentialsError(
            f"Could not verify AWS credentials ({exc}). "
            "Check AWS_PROFILE / `aws sts get-caller-identity`."
        ) from exc
    return AwsIdentity(account=resp["Account"], arn=resp["Arn"])
