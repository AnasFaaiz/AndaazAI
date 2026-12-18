"""Tests for the AWS identity preflight. No AWS calls are made."""

import pytest
from botocore.exceptions import NoCredentialsError

from andaazai.aws.identity import AwsCredentialsError, AwsIdentity, get_identity
from andaazai.cli import build_parser, confirm_aws_target
from andaazai.config import Settings

IDENTITY = AwsIdentity(account="111122223333", arn="arn:aws:iam::111122223333:user/me")
CFG = Settings(_env_file=None, s3_bucket_name="my-bucket")


class FakeSts:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def get_caller_identity(self) -> dict:
        if self.error:
            raise self.error
        return {"Account": IDENTITY.account, "Arn": IDENTITY.arn}


def test_get_identity_returns_account_and_arn() -> None:
    assert get_identity(CFG, client=FakeSts()) == IDENTITY


def test_get_identity_wraps_credential_errors() -> None:
    with pytest.raises(AwsCredentialsError, match="Could not verify AWS credentials"):
        get_identity(CFG, client=FakeSts(NoCredentialsError()))


def test_yes_flag_skips_prompt_and_shows_account(capsys: pytest.CaptureFixture[str]) -> None:
    result = confirm_aws_target(CFG, True, identity_fn=lambda _: IDENTITY, interactive=False)
    out = capsys.readouterr().out
    assert result == IDENTITY and "111122223333" in out and "my-bucket" in out


def test_interactive_accepts_y_and_rejects_everything_else() -> None:
    confirm_aws_target(
        CFG, False, identity_fn=lambda _: IDENTITY, input_fn=lambda _: "y", interactive=True
    )
    with pytest.raises(SystemExit, match="Aborted"):
        confirm_aws_target(
            CFG, False, identity_fn=lambda _: IDENTITY, input_fn=lambda _: "", interactive=True
        )


def test_non_interactive_without_yes_refuses() -> None:
    with pytest.raises(SystemExit, match="--yes"):
        confirm_aws_target(CFG, False, identity_fn=lambda _: IDENTITY, interactive=False)


def test_bad_credentials_exit_cleanly() -> None:
    def broken(_: Settings) -> AwsIdentity:
        raise AwsCredentialsError("no creds")

    with pytest.raises(SystemExit, match="no creds"):
        confirm_aws_target(CFG, True, identity_fn=broken)


def test_cli_has_yes_flag() -> None:
    args = build_parser().parse_args(["process", "v.mp4", "--dish", "Halwa", "--yes"])
    assert args.yes is True
