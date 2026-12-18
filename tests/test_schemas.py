"""Tests validating the target recipe.json schema from CONTEXT.md."""

from andaazai.schemas import Recipe


def test_recipe_schema_matches_context_example() -> None:
    sample = {
        "dish_name": "Gajar ka Halwa",
        "dadis_twists": [
            "Adds khoya at the end instead of reducing milk for 45 minutes",
            "Roasts crushed cardamom directly in ghee before adding carrots",
        ],
        "ingredients": [
            {
                "item": "Ghee",
                "spoken_cue": "thoda sa ghee",
                "visual_anchor": "1 small metal serving spoon",
                "estimated_quantity": "~2 tbsp",
                "confidence": "high",
                "clip_timestamp": {"start_sec": 12, "end_sec": 18},
            }
        ],
        "steps": [
            {
                "step_number": 2,
                "instruction": "Sauté the grated carrots on medium heat until moisture evaporates and color deepens.",
                "spoken_quote": "Jab tak rang badal jaye aur paani sukh jaye",
                "visual_checkpoint": {
                    "before_frame_url": "s3://andaazai-media/step2_before.jpg",
                    "ready_frame_url": "s3://andaazai-media/step2_ready.jpg",
                    "what_to_look_for": "Carrots shrink in volume, turn deep orange-red, no liquid pooling at the base.",
                },
                "confidence": "high",
                "clip_timestamp": {"start_sec": 65, "end_sec": 74},
            }
        ],
    }

    recipe = Recipe.model_validate(sample)
    assert recipe.dish_name == "Gajar ka Halwa"
    assert len(recipe.dadis_twists) == 2
    assert recipe.ingredients[0].visual_anchor == "1 small metal serving spoon"
    assert recipe.steps[0].visual_checkpoint is not None
    assert recipe.steps[0].visual_checkpoint.before_frame_url.startswith("s3://")
