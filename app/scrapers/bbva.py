import time
from datetime import datetime, timezone
from typing import Any, Optional

from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests

from app.schemas.opportunity import OpportunityCreate

WORKDAY_BASE_URL = "https://bbva.wd3.myworkdayjobs.com/wday/cxs/bbva/BBVA"
WORKDAY_LIST_URL = f"{WORKDAY_BASE_URL}/jobs"
WORKDAY_SITE_URL = "https://bbva.wd3.myworkdayjobs.com/es/BBVA"

ARGENTINA_COUNTRY_ID = "e42ad5eac46d4cc9b367ceaef42577c5"
PAGE_SIZE = 20


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _html_to_text(html_content: Optional[str]) -> Optional[str]:
    if not html_content:
        return None
    soup = BeautifulSoup(html_content, "html.parser")
    text = soup.get_text(separator="\n", strip=True)
    return text if text else None


def _parse_start_date(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    try:
        dt = datetime.strptime(date_str.strip(), "%Y-%m-%d")
        return dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _format_employment_type(
    time_type: Optional[str],
    remote_type: Optional[str],
) -> Optional[str]:
    parts = [p for p in (_clean_text(time_type), _clean_text(remote_type)) if p]
    return " | ".join(parts) if parts else None


def _format_location(
    info: dict[str, Any],
    fallback_location: Optional[str],
) -> Optional[str]:
    base_loc = _clean_text(info.get("location")) or _clean_text(fallback_location)
    req_loc = info.get("jobRequisitionLocation") or {}
    descriptor = _clean_text(req_loc.get("descriptor"))

    if base_loc and descriptor and descriptor.lower() not in base_loc.lower():
        return f"{base_loc} ({descriptor})"
    return base_loc or descriptor


def fetch_bbva_opportunities(
    country_ids: Optional[list[str]] = None,
    timeout: float = 30.0,
    detail_delay_seconds: float = 0.25,
) -> list[OpportunityCreate]:
    target_countries = country_ids if country_ids is not None else [ARGENTINA_COUNTRY_ID]

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": "https://bbva.wd3.myworkdayjobs.com",
        "Referer": WORKDAY_SITE_URL,
    }

    applied_facets: dict[str, list[str]] = {}
    if target_countries:
        applied_facets["locationCountry"] = target_countries

    listings: list[dict[str, Any]] = []

    with curl_requests.Session(impersonate="chrome", timeout=timeout, headers=headers) as client:
        offset = 0
        total: Optional[int] = None

        while total is None or offset < total:
            payload = {
                "appliedFacets": applied_facets,
                "limit": PAGE_SIZE,
                "offset": offset,
                "searchText": "",
            }
            list_res = client.post(WORKDAY_LIST_URL, json=payload)
            list_res.raise_for_status()
            data = list_res.json()

            if total is None:
                total = int(data.get("total", 0))

            batch = data.get("jobPostings") or []
            if not batch:
                break

            listings.extend(batch)
            offset += len(batch)

        opportunities: list[OpportunityCreate] = []
        seen_paths: set[str] = set()

        for item in listings:
            external_path = _clean_text(item.get("externalPath"))
            if not external_path or external_path in seen_paths:
                continue
            seen_paths.add(external_path)

            if detail_delay_seconds > 0:
                time.sleep(detail_delay_seconds)

            detail_res = client.get(f"{WORKDAY_BASE_URL}{external_path}")
            detail_res.raise_for_status()
            detail_json = detail_res.json()
            info: dict[str, Any] = detail_json.get("jobPostingInfo") or {}

            title = _clean_text(info.get("title")) or _clean_text(item.get("title"))
            if not title:
                continue

            bullet_fields = item.get("bulletFields") or []
            fallback_req_id = _clean_text(bullet_fields[0]) if bullet_fields else None
            external_id = (
                _clean_text(info.get("jobReqId"))
                or fallback_req_id
                or _clean_text(info.get("id"))
            )

            application_url = (
                _clean_text(info.get("externalUrl"))
                or f"https://bbva.wd3.myworkdayjobs.com/BBVA{external_path}"
            )

            description_html = _clean_text(info.get("jobDescription"))
            description_text = _html_to_text(description_html)

            location_str = _format_location(info, item.get("locationsText"))
            employment_type = _format_employment_type(
                info.get("timeType"),
                info.get("remoteType") or item.get("remoteType"),
            )
            published_at = _parse_start_date(info.get("startDate"))

            raw_data = {
                "listing": item,
                "detail": info,
            }

            opportunities.append(
                OpportunityCreate(
                    company="BBVA",
                    external_id=external_id,
                    title=title,
                    location=location_str,
                    department=None,
                    employment_type=employment_type,
                    description=description_text,
                    application_url=application_url,
                    published_at=published_at,
                    raw_data=raw_data,
                )
            )

    return opportunities