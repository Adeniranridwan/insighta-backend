from sqlalchemy import Column, String, Float, Integer, DateTime, Boolean, Index
from sqlalchemy.dialects.postgresql import UUID
from datetime import datetime, timezone
from app.database import Base


class Profile(Base):
    __tablename__ = "profiles"

    id                  = Column(UUID(as_uuid=True), primary_key=True)
    name                = Column(String, unique=True, nullable=False)
    gender              = Column(String, nullable=False)
    gender_probability  = Column(Float, nullable=False)
    age                 = Column(Integer, nullable=False)
    age_group           = Column(String, nullable=False)
    country_id          = Column(String(2), nullable=False)
    country_name        = Column(String, nullable=False)
    country_probability = Column(Float, nullable=False)
    created_at          = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


Index("ix_profiles_gender", Profile.gender)
Index("ix_profiles_age_group", Profile.age_group)
Index("ix_profiles_country_id", Profile.country_id)
Index("ix_profiles_age", Profile.age)


class User(Base):
    __tablename__ = "users"

    id            = Column(UUID(as_uuid=True), primary_key=True)
    github_id     = Column(String, unique=True, nullable=False)
    username      = Column(String, nullable=False)
    email         = Column(String, nullable=True)
    avatar_url    = Column(String, nullable=True)
    role          = Column(String, default="analyst", nullable=False)   # "admin" | "analyst"
    is_active     = Column(Boolean, default=True, nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    created_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id         = Column(UUID(as_uuid=True), primary_key=True)
    user_id    = Column(UUID(as_uuid=True), nullable=False)
    token      = Column(String, unique=True, nullable=False)
    is_revoked = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime(timezone=True), nullable=False)
