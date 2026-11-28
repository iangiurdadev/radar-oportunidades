from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from app.database.connection import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Opportunity(Base):
    __tablename__ = "opportunities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    company = Column(String(120), nullable=False, index=True)
    external_id = Column(String(255), nullable=True)
    title = Column(String(255), nullable=False)
    location = Column(String(255), nullable=True)
    department = Column(String(150), nullable=True)
    employment_type = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    application_url = Column(String(500), nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)

    first_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    is_internship = Column(Boolean, nullable=False, default=False, index=True)
    raw_data = Column(JSONB, nullable=False)

    __table_args__ = (
        UniqueConstraint("company", "external_id", name="uq_company_external_id"),
        Index("ix_opportunities_company_active", "company", "is_active"),
    )


class ScrapingRun(Base):
    __tablename__ = "scraping_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    company = Column(String(120), nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    found_count = Column(Integer, nullable=False, default=0)
    new_count = Column(Integer, nullable=False, default=0)
    updated_count = Column(Integer, nullable=False, default=0)
    status = Column(String(30), nullable=False, default="running")  # running | success | failed
    error_message = Column(Text, nullable=True)