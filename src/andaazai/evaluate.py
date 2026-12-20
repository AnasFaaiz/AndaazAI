"""Loose comparison of a recipe.json against a hand-checked "golden" expectation file.

LLM wording varies run to run, so this does NOT diff text. It checks that expected ingredients are
present (by alias), that quantities the cook actually *said* appear, that known failure patterns do
not come back (e.g. water and milk mixed up), and that the step count is plausible. It is a tool
for judging prompt changes, not a pass/fail gate.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from andaazai.schemas import Ingredient, Recipe


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class EvalReport:
    dish_name: str
    status_note: str
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(c.ok for c in self.checks)

    @property
    def total(self) -> int:
        return len(self.checks)

    @property
    def score(self) -> float:
        return self.passed / self.total if self.total else 1.0


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def _find(ingredients: list[Ingredient], aliases: list[str]) -> list[Ingredient]:
    wanted = [a.lower() for a in aliases]
    return [i for i in ingredients if any(a in f"{i.item} {i.spoken_cue}".lower() for a in wanted)]


def evaluate(recipe: Recipe, golden: dict) -> EvalReport:
    report = EvalReport(dish_name=golden.get("dish_name", ""), status_note=golden.get("status", ""))
    add = report.checks.append

    for exp in golden.get("ingredients", []):
        name = exp["item"]
        found = _find(recipe.ingredients, [name, *exp.get("aliases", [])])
        if not found:
            if exp.get("optional"):
                continue
            add(Check(f"{name}: present", False, "not found in the recipe"))
            continue
        add(Check(f"{name}: present", True, f"as '{found[0].item}'"))
        options = [_norm(q) for q in exp.get("quantity_any", [])]
        if options:
            quantities = [i.estimated_quantity for i in found]
            hit = any(o in _norm(q) for q in quantities for o in options)
            add(
                Check(
                    f"{name}: quantity {exp['quantity_any'][0]}",
                    hit,
                    f"got {quantities}" if not hit else quantities[0],
                )
            )

    for rule in golden.get("forbidden", []):
        bad = [
            i.item
            for i in recipe.ingredients
            if rule["item_contains"].lower() in i.item.lower()
            and rule["text_contains"].lower() in f"{i.visual_anchor} {i.estimated_quantity}".lower()
        ]
        add(Check(f"avoid: {rule['why']}", not bad, f"offending: {bad}" if bad else ""))

    steps = golden.get("step_count")
    if steps:
        n = len(recipe.steps)
        add(
            Check(
                f"steps: {steps['min']}-{steps['max']}",
                steps["min"] <= n <= steps["max"],
                f"got {n}",
            )
        )
    return report


def format_report(report: EvalReport) -> str:
    lines = [f"{report.dish_name}: {report.passed}/{report.total} checks ({report.score:.0%})"]
    if report.status_note:
        lines.append(f"Golden status: {report.status_note}")
    for c in report.checks:
        lines.append(
            f"  [{'ok' if c.ok else 'MISS'}] {c.name}" + (f"  ({c.detail})" if c.detail else "")
        )
    return "\n".join(lines)


def load_golden(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
