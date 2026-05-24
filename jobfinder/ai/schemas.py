from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RankingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fit_score: float = Field(ge=1, le=10)
    apply_recommendation: Literal["apply", "maybe", "skip"]
    priority: Literal["high", "medium", "low"]
    fit_reason: str
    matched_skills: list[str]
    missing_requirements: list[str]
    resume_keywords_to_emphasize: list[str]
    cover_letter_angle: str
    location_advantage: bool
    location_reason: str
    deep_technical_match: bool
    deep_technical_match_reason: str
    degree_warning: str
    warnings: list[str]


class CoverLetterResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opening: str
    body_paragraph_1: str
    body_paragraph_2: str
    body_paragraph_3: str
    closing: str
    key_skills_to_highlight: list[str]
    cautions: list[str]
