from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Source = Literal["resume", "manual", "linkedin_export", "linkedin_text", "github", "portfolio"]
ExperienceLevel = Literal["intern", "entry", "mid", "senior", "lead"]
RemotePref = Literal["remote", "hybrid", "onsite", "any"]


class SkillItem(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    source: Source = "manual"
    confirmed: bool = True
    id: str | None = None


class EducationItem(BaseModel):
    institution: str = ""
    degree: str = ""
    field: str = ""
    start: str | None = None
    end: str | None = None
    source: Source = "manual"
    confirmed: bool = True
    id: str | None = None


class ExperienceItem(BaseModel):
    company: str = ""
    title: str = ""
    start: str | None = None
    end: str | None = None
    description: str | None = None
    source: Source = "manual"
    confirmed: bool = True
    id: str | None = None


class ProjectItem(BaseModel):
    name: str = ""
    description: str | None = None
    url: str | None = None
    skills: list[str] = Field(default_factory=list)
    source: Source = "manual"
    confirmed: bool = True
    id: str | None = None


class CertificationItem(BaseModel):
    name: str = ""
    issuer: str | None = None
    year: str | None = None
    source: Source = "manual"
    confirmed: bool = True
    id: str | None = None


class AchievementItem(BaseModel):
    title: str = ""
    description: str | None = None
    source: Source = "manual"
    confirmed: bool = True
    id: str | None = None


class ProfileBase(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    location: str | None = None
    experience_level: ExperienceLevel | None = None
    years_experience: float | None = Field(default=None, ge=0, le=70)
    target_roles: list[str] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list)
    remote_pref: RemotePref | None = None
    employment_types: list[str] = Field(default_factory=list)
    salary_min: float | None = Field(default=None, ge=0)
    salary_currency: str | None = None
    skills: list[SkillItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    experience: list[ExperienceItem] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    certifications: list[CertificationItem] = Field(default_factory=list)
    achievements: list[AchievementItem] = Field(default_factory=list)

    @field_validator("linkedin_url")
    @classmethod
    def validate_linkedin(cls, v: str | None) -> str | None:
        if not v:
            return None
        s = v.strip()
        if "linkedin.com/" not in s.lower():
            raise ValueError("linkedin_url must be a linkedin.com URL")
        if not s.lower().startswith(("http://", "https://")):
            s = "https://" + s
        return s

    @field_validator("github_url")
    @classmethod
    def validate_github(cls, v: str | None) -> str | None:
        if not v:
            return None
        s = v.strip()
        if "github.com/" not in s.lower():
            raise ValueError("github_url must be a github.com URL")
        if not s.lower().startswith(("http://", "https://")):
            s = "https://" + s
        return s

    @field_validator("portfolio_url")
    @classmethod
    def validate_portfolio(cls, v: str | None) -> str | None:
        if not v:
            return None
        s = v.strip()
        if not s.lower().startswith(("http://", "https://")):
            s = "https://" + s
        return s


class ProfileUpdate(ProfileBase):
    pass


class ProfileOut(ProfileBase):
    model_config = ConfigDict(from_attributes=True)
    user_id: uuid.UUID
    profile_version: int = 1
    updated_at: datetime
    source_resume_id: uuid.UUID | None = None

    @field_validator(
        "target_roles",
        "preferred_locations",
        "employment_types",
        "skills",
        "education",
        "experience",
        "projects",
        "certifications",
        "achievements",
        mode="before",
    )
    @classmethod
    def none_to_empty(cls, v: Any) -> Any:
        return [] if v is None else v


class ProfileImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    status: str
    extracted_json: dict[str, Any] | None = None
    created_at: datetime


class LinkedInTextIn(BaseModel):
    text: str = Field(min_length=20, max_length=50_000)


class UrlImportIn(BaseModel):
    url: str = Field(min_length=5, max_length=1000)


class ConfirmItemIn(BaseModel):
    item_id: str


class ConfirmItemOut(BaseModel):
    profile: ProfileOut
    rematch_inline: int = 0
