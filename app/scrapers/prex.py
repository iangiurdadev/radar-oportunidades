import re
import time
from typing import Any, Optional

from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests

from app.schemas.opportunity import OpportunityCreate

BAMBOOHR_BASE_URL = "https://prex.bamboohr.com/careers"
BAMBOOHR_LIST_URL = f"{BAMBOOHR_BASE_URL}/list"

LOCATION_TYPE_LABELS = {
    "1": "Remoto",
    "2": "Híbrido",
}


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    if not cleaned or cleaned == "*":
        return None
    return cleaned


def _html_to_text(html_content: Optional[str]) -> Optional[str]:
    if not html_content:
        return None
    soup = BeautifulSoup(html_content, "html.parser")
    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in soup.get_text(separator="\n").splitlines()
    ]
    cleaned_lines = [line for line in lines if line]
    return "\n".join(cleaned_lines) if cleaned_lines else None


def _resolve_modality(
    listing_item: dict[str, Any],
    detail_job: dict[str, Any],
) -> Optional[str]:
    is_remote = detail_job.get("isRemote")
    if is_remote is None:
        is_remote = listing_item.get("isRemote")

    if is_remote is True:
        return "Remoto"

    loc_type = _clean_text(detail_job.get("locationType") or listing_item.get("locationType"))
    if loc_type and loc_type in LOCATION_TYPE_LABELS:
        return LOCATION_TYPE_LABELS[loc_type]

    return None


def _format_location(
    listing_item: dict[str, Any],
    detail_job: dict[str, Any],
) -> Optional[str]:
    loc = detail_job.get("location") or listing_item.get("location") or {}
    city = _clean_text(loc.get("city"))
    state = _clean_text(loc.get("state"))
    country = _clean_text(loc.get("addressCountry"))

    parts: list[str] = []
    for part in (city, state, country):
        if part and part.lower() not in {p.lower() for p in parts}:
            parts.append(part)

    return ", ".join(parts) if parts else None


def _format_employment_type(
    listing_item: dict[str, Any],
    detail_job: dict[str, Any],
) -> Optional[str]:
    status = _clean_text(
        detail_job.get("employmentStatusLabel")
        or listing_item.get("employmentStatusLabel")
        or detail_job.get("employmentType")
        or listing_item.get("employmentType")
    )
    modality = _resolve_modality(listing_item, detail_job)
    parts = [p for p in (status, modality) if p]
    return " | ".join(parts) if parts else None


def fetch_prex_opportunities(
    timeout: float = 30.0,
    detail_delay_seconds: float = 0.2,
) -> list[OpportunityCreate]:
    headers = {
        "Accept": "application/json",
        "Referer": BAMBOOHR_BASE_URL,
    }

    opportunities: list[OpportunityCreate] = []
    seen_ids: set[str] = set()

    with curl_requests.Session(impersonate="chrome", timeout=timeout, headers=headers) as client:
        list_res = client.get(BAMBOOHR_LIST_URL)
        list_res.raise_for_status()
        list_data = list_res.json()

        listings: list[dict[str, Any]] = list_data.get("result") or []

        for item in listings:
            external_id = _clean_text(item.get("id"))
            if not external_id or external_id in seen_ids:
                continue
            seen_ids.add(external_id)

            if detail_delay_seconds > 0:
                time.sleep(detail_delay_seconds)

            detail_res = client.get(f"{BAMBOOHR_BASE_URL}/{external_id}/detail")
            detail_res.raise_for_status()
            detail_json = detail_res.json()
            detail_job: dict[str, Any] = (detail_json.get("result") or {}).get("jobOpening") or {}

            title = _clean_text(detail_job.get("jobOpeningName")) or _clean_text(item.get("jobOpeningName"))
            if not title:
                continue

            department = _clean_text(detail_job.get("departmentLabel")) or _clean_text(item.get("departmentLabel"))
            location_str = _format_location(item, detail_job)
            employment_type = _format_employment_type(item, detail_job)

            description_html = detail_job.get("description")
            description_text = _html_to_text(description_html)

            application_url = (
                _clean_text(detail_job.get("jobOpeningShareUrl"))
                or f"{BAMBOOHR_BASE_URL}/{external_id}"
            )

            raw_data = {
                "listing": item,
                "detail": detail_job,
            }

            opportunities.append(
                OpportunityCreate(
                    company="Prex",
                    external_id=external_id,
                    title=title,
                    location=location_str,
                    department=department,
                    employment_type=employment_type,
                    description=description_text,
                    application_url=application_url,
                    published_at=None,
                    raw_data=raw_data,
                )
            )

    return opportunities