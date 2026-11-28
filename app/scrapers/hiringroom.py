import re
import time
from typing import Any, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests

from app.schemas.opportunity import OpportunityCreate

VACANCY_ID_PATTERN = re.compile(r"/jobs/get_vacancy/([a-f0-9]+)(?:$|[/?#])", re.IGNORECASE)


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned if cleaned else None


def _extract_icon_sibling_text(card: BeautifulSoup, icon_class: str) -> Optional[str]:
    icon = card.find("i", class_=icon_class)
    if not icon or not icon.parent:
        return None
    return _clean_text(icon.parent.get_text(" ", strip=True))


def _parse_card_metadata(card_anchor: BeautifulSoup) -> dict[str, Any]:
    title_el = card_anchor.select_one("h4.name__vacancy")
    title = _clean_text(title_el.get_text(" ", strip=True)) if title_el else None

    location = _extract_icon_sibling_text(card_anchor, "hr-Location-pin")
    department = _extract_icon_sibling_text(card_anchor, "hr-Work-area")

    tags_container = card_anchor.select_one(".modalityShow .vacancy-tags") or card_anchor
    tag_spans = tags_container.select("span.tag-vacancy")

    tags: list[str] = []
    seniority: Optional[str] = None
    employment_parts: list[str] = []

    for span in tag_spans:
        tag_text = _clean_text(span.get_text(" ", strip=True))
        if not tag_text:
            continue
        tags.append(tag_text)

        if span.find("i", class_="hr-Campus"):
            seniority = tag_text
        else:
            employment_parts.append(tag_text)

    time_el = card_anchor.select_one(".modalityShow .vacancy-time, .vacancy-time")
    posted_relative = _clean_text(time_el.get_text(" ", strip=True)) if time_el else None

    return {
        "title": title,
        "location": location,
        "department": department,
        "employment_type": " | ".join(employment_parts) if employment_parts else None,
        "seniority": seniority,
        "tags": tags,
        "posted_relative": posted_relative,
    }


def _parse_detail_description(detail_html: str) -> tuple[Optional[str], Optional[str]]:
    soup = BeautifulSoup(detail_html, "html.parser")
    desc_block = soup.select_one("div.main__description")

    if desc_block is None:
        return None, None

    description_html = str(desc_block)
    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in desc_block.get_text(separator="\n").splitlines()
    ]
    cleaned_lines = [line for line in lines if line]
    description_text = "\n".join(cleaned_lines) if cleaned_lines else None

    return description_text, description_html


def fetch_hiringroom_opportunities(
    company_name: str,
    base_url: str,
    timeout: float = 30.0,
    detail_delay_seconds: float = 0.25,
) -> list[OpportunityCreate]:
    normalized_base = base_url.rstrip("/")
    jobs_list_url = f"{normalized_base}/jobs"

    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
        "Referer": jobs_list_url,
    }

    opportunities: list[OpportunityCreate] = []
    seen_ids: set[str] = set()

    with curl_requests.Session(impersonate="chrome", timeout=timeout, headers=headers) as client:
        list_res = client.get(jobs_list_url)
        list_res.raise_for_status()

        soup = BeautifulSoup(list_res.text, "html.parser")
        anchors = soup.select('a[href*="/jobs/get_vacancy/"]')

        for anchor in anchors:
            raw_href = (anchor.get("href") or "").strip()
            if not raw_href or "/candidates/" in raw_href:
                continue

            full_url = urljoin(f"{normalized_base}/", raw_href)
            if not full_url.startswith(normalized_base):
                continue

            match = VACANCY_ID_PATTERN.search(full_url)
            if not match:
                continue

            external_id = match.group(1)
            if external_id in seen_ids:
                continue
            seen_ids.add(external_id)

            card_meta = _parse_card_metadata(anchor)
            title = card_meta["title"]
            if not title:
                continue

            if detail_delay_seconds > 0:
                time.sleep(detail_delay_seconds)

            detail_res = client.get(full_url)
            detail_res.raise_for_status()
            description_text, description_html = _parse_detail_description(detail_res.text)

            raw_data = {
                "source_portal": normalized_base,
                "external_id": external_id,
                "url": full_url,
                "title": title,
                "location": card_meta["location"],
                "department": card_meta["department"],
                "employment_type": card_meta["employment_type"],
                "seniority": card_meta["seniority"],
                "tags": card_meta["tags"],
                "posted_relative": card_meta["posted_relative"],
                "description_html": description_html,
            }

            opportunities.append(
                OpportunityCreate(
                    company=company_name,
                    external_id=external_id,
                    title=title,
                    location=card_meta["location"],
                    department=card_meta["department"],
                    employment_type=card_meta["employment_type"],
                    description=description_text,
                    application_url=full_url,
                    published_at=None,
                    raw_data=raw_data,
                )
            )

    return opportunities