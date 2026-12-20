"""Pydantic schemas for the AndaazAI pipeline and target recipe.json output."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

ConfidenceLevel = Literal["high", "medium", "low"]


class ClipTimestamp(BaseModel):
    start_sec: float = Field(..., ge=0, description="Start time of the micro-clip in seconds.")
    end_sec: float = Field(..., ge=0, description="End time of the micro-clip in seconds.")

    @model_validator(mode="after")
    def _end_not_before_start(self) -> "ClipTimestamp":
        if self.end_sec < self.start_sec:
            raise ValueError("end_sec must be >= start_sec")
        return self


class Ingredient(BaseModel):
    item: str = Field(..., description="Normalized ingredient name (e.g., 'Ghee').")
    spoken_cue: str = Field(
        ..., description="Original verbal cue from the cook (e.g., 'thoda sa ghee')."
    )
    visual_anchor: str = Field(
        ...,
        description="Observed vessel or gesture (e.g., '1 small metal serving spoon').",
    )
    estimated_quantity: str = Field(
        ...,
        description="Beginner-friendly converted quantity (e.g., '~2 tbsp').",
    )
    confidence: ConfidenceLevel = Field(
        ...,
        description="Honest confidence level; use 'low' if steam/angle obscures the action.",
    )
    clip_timestamp: ClipTimestamp


class VisualCheckpoint(BaseModel):
    before_frame_url: str = Field(
        ..., description="URL of the 'before' state frame (presigned HTTPS or s3://)."
    )
    ready_frame_url: str = Field(
        ..., description="URL of the 'ready' state frame (presigned HTTPS or s3://)."
    )
    what_to_look_for: str = Field(
        ...,
        description="Visual cues telling the cook when the step is complete.",
    )


class RecipeStep(BaseModel):
    step_number: int = Field(..., ge=1)
    instruction: str = Field(..., description="Clear, beginner-proof cooking instruction.")
    spoken_quote: str = Field(..., description="Relevant quote from the cook's narration.")
    visual_checkpoint: VisualCheckpoint | None = Field(
        default=None,
        description="Optional Before -> Ready visual checkpoint for state-change steps.",
    )
    confidence: ConfidenceLevel
    clip_timestamp: ClipTimestamp


class Recipe(BaseModel):
    """Target output schema matching recipe.json."""

    dish_name: str
    dadis_twists: list[str] = Field(
        default_factory=list,
        description="Notable differences compared to a canonical baseline of the dish.",
    )
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[RecipeStep] = Field(default_factory=list)
    warnings: list[str] = Field(
        default_factory=list,
        description="Honest caveats about the result, e.g. sparse narration. Empty when none.",
    )


# --- Internal Pipeline Models ---


class TranscriptSegment(BaseModel):
    start_sec: float
    end_sec: float
    text: str


class TranscriptWord(BaseModel):
    start_sec: float
    end_sec: float
    text: str
    confidence: float | None = None


class Transcript(BaseModel):
    """Parsed Transcribe output: sentence-level segments for the LLM, words for clip timing."""

    segments: list[TranscriptSegment] = Field(default_factory=list)
    words: list[TranscriptWord] = Field(default_factory=list)


class AmbiguousMoment(BaseModel):
    timestamp_sec: float
    spoken_quote: str
    reason: Literal["vague_quantity", "deictic_reference", "visual_state_cue"]
    notes: str = ""


class FlaggedMoments(BaseModel):
    """Stage 1 output: moments where the narration is underspecified (1-10, aim for 5-10)."""

    moments: list[AmbiguousMoment] = Field(..., min_length=1, max_length=30)


class MomentInspectionResult(BaseModel):
    timestamp_sec: float
    filmstrip_s3_uri: str
    visual_anchor: str
    estimated_quantity: str | None = None
    visual_observation: str
    confidence: ConfidenceLevel


# --- Synthesis draft (LLM output): same shape as Recipe, but without frame URLs ---


class CheckpointDraft(BaseModel):
    """Times to grab the Before and Ready frames; code turns these into real frame URIs."""

    before_sec: float = Field(..., ge=0)
    ready_sec: float = Field(..., ge=0)
    what_to_look_for: str


class RecipeStepDraft(BaseModel):
    step_number: int = Field(..., ge=1)
    instruction: str
    spoken_quote: str
    checkpoint: CheckpointDraft | None = None
    confidence: ConfidenceLevel
    clip_timestamp: ClipTimestamp


class RecipeDraft(BaseModel):
    dish_name: str
    dadis_twists: list[str] = Field(default_factory=list)
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[RecipeStepDraft] = Field(default_factory=list)
