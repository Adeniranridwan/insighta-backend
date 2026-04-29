from pydantic import BaseModel
from datetime import datetime
from uuid import UUID
from typing import Optional


# ── Profile ──────────────────────────────────────────────────────────────────

class ProfileOut(BaseModel):
    id: UUID
    name: str
    gender: str
    gender_probability: float
    age: int
    age_group: str
    country_id: str
    country_name: str
    country_probability: float
    created_at: datetime

    class Config:
        from_attributes = True


class PaginationLinks(BaseModel):
    self: str
    next: Optional[str]
    prev: Optional[str]


class ProfileListResponse(BaseModel):
    status: str
    page: int
    limit: int
    total: int
    total_pages: int
    links: PaginationLinks
    data: list[ProfileOut]


class ProfileCreateRequest(BaseModel):
    name: str


class ProfileCreateResponse(BaseModel):
    status: str
    data: ProfileOut


# ── Auth ─────────────────────────────────────────────────────────────────────

class TokenResponse(BaseModel):
    status: str
    access_token: str
    refresh_token: str


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: UUID
    github_id: str
    username: str
    email: Optional[str]
    avatar_url: Optional[str]
    role: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class MeResponse(BaseModel):
    status: str
    data: UserOut


# ── Errors ───────────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    status: str = "error"
    message: str
