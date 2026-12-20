from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.matching.weights import DEFAULT_PREFS, DEFAULT_WEIGHTS


class MatchWeights(BaseModel):
    skills: int = Field(default=DEFAULT_WEIGHTS["skills"], ge=0, le=100)
    role: int = Field(default=DEFAULT_WEIGHTS["role"], ge=0, le=100)
    experience: int = Field(default=DEFAULT_WEIGHTS["experience"], ge=0, le=100)
    location: int = Field(default=DEFAULT_WEIGHTS["location"], ge=0, le=100)
    education_projects: int = Field(default=DEFAULT_WEIGHTS["education_projects"], ge=0, le=100)
    employment_salary: int = Field(default=DEFAULT_WEIGHTS["employment_salary"], ge=0, le=100)

    @model_validator(mode="after")
    def sum_to_100(self) -> MatchWeights:
        if self.skills + self.role + self.experience + self.location + self.education_projects + self.employment_salary != 100:
            raise ValueError("match weights must sum to 100")
        return self


class MatchPrefs(BaseModel):
    min_score_to_show: int = Field(default=DEFAULT_PREFS["min_score_to_show"], ge=0, le=100)
    include_stale: bool = DEFAULT_PREFS["include_stale"]
    include_unknown_location: bool = DEFAULT_PREFS["include_unknown_location"]
    excluded_companies: list[str] = Field(default_factory=list)
    excluded_title_keywords: list[str] = Field(default_factory=list)
    boost_title_keywords: list[str] = Field(default_factory=list)
    hide_agencies: bool = DEFAULT_PREFS["hide_agencies"]
    max_seniority_gap: int = Field(default=DEFAULT_PREFS["max_seniority_gap"], ge=0, le=4)


class SettingsUpdate(BaseModel):
    notify_email: bool | None = None
    digest_frequency: Literal["off", "daily", "weekly"] | None = None
    source_prefs: dict[str, Any] | None = None
    match_weights: MatchWeights | None = None
    match_prefs: MatchPrefs | None = None


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    notify_email: bool = False
    digest_frequency: str = "off"
    source_prefs: dict[str, Any] | None = None
    match_weights: MatchWeights = Field(default_factory=MatchWeights)
    match_prefs: MatchPrefs = Field(default_factory=MatchPrefs)


class SuggestionApplyIn(BaseModel):
    profile: dict[str, Any] | None = None
    match_prefs: dict[str, Any] | None = None
    match_weights: dict[str, Any] | None = None
    source: str | None = None


class SuggestionApplyOut(BaseModel):
    settings: SettingsOut
    profile: Any
    rematch_inline: int = 0
