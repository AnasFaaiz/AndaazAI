"""Text-LLM seam: one method that returns a validated Pydantic object.

The pipeline depends on the `ModelClient` protocol so tests (and dry-run mode) can swap in a
fake. `StrandsModelClient` is the real implementation on top of AWS Strands + Amazon Bedrock.
"""

from typing import Protocol, TypeVar

from pydantic import BaseModel
from strands import Agent
from strands.models import BedrockModel
from strands.types.exceptions import StructuredOutputException

from andaazai.config import Settings

T = TypeVar("T", bound=BaseModel)


class ModelOutputError(ValueError):
    """The model did not return output that validates against the requested schema."""


class ModelClient(Protocol):
    def structured(self, model_cls: type[T], system_prompt: str, prompt: str) -> T: ...


class StrandsModelClient:
    def __init__(self, settings: Settings) -> None:
        self._model = BedrockModel(
            model_id=settings.bedrock_text_model_id,
            region_name=settings.aws_region,
        )

    def structured(self, model_cls: type[T], system_prompt: str, prompt: str) -> T:
        agent = Agent(
            model=self._model,
            system_prompt=system_prompt,
            tools=[],
            callback_handler=None,
        )
        try:
            result = agent(prompt, structured_output_model=model_cls)
        except StructuredOutputException as exc:
            raise ModelOutputError(str(exc)) from exc
        if result.structured_output is None:
            raise ModelOutputError(f"model returned no {model_cls.__name__}")
        return result.structured_output
