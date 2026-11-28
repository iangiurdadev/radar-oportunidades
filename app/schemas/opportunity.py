from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


class OpportunityCreate(BaseModel):
    company: str = "Naranja X"
    external_id: Optional[str] = None
    title: str
    location: Optional[str] = None
    department: Optional[str] = None
    employment_type: Optional[str] = None
    description: Optional[str] = None
    application_url: str
    published_at: Optional[datetime] = None
    raw_data: dict[str, Any] = Field(default_factory=dict)