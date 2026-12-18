"""Amazon Bedrock Converse API wrapper for multimodal filmstrip inspection."""

from pathlib import Path

import boto3

from andaazai.config import Settings


class BedrockVisionClient:
    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.bedrock_vision_model_id
        self.client = boto3.client("bedrock-runtime", region_name=settings.aws_region)

    def inspect_filmstrip(
        self,
        image_path: Path,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Send a labeled horizontal filmstrip image + prompt to Bedrock Vision."""
        image_bytes = image_path.read_bytes()
        image_format = "jpeg" if image_path.suffix.lower() in {".jpg", ".jpeg"} else "png"

        response = self.client.converse(
            modelId=self.model_id,
            system=[{"text": system_prompt}],
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "image": {
                                "format": image_format,
                                "source": {"bytes": image_bytes},
                            }
                        },
                        {"text": user_prompt},
                    ],
                }
            ],
            inferenceConfig={"temperature": 0.2, "maxTokens": 1024},
        )
        return response["output"]["message"]["content"][0]["text"]
