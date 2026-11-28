import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Optional

from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests

from app.schemas.opportunity import OpportunityCreate

UNC_INFORMATICA_FEED_URL = (
    "https://capitalhumano.informatica.unc.edu.ar/"
    "?feed=job_feed&job_types&search_location&job_categories&search_keywords&author"
)

NAMESPACES = {
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "job_listing": "https://wpjobmanager.com/job-listing-rss-feed/",
}


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned if cleaned else None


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


def _find_first_text(item: ET.Element, tags: list[str]) -> Optional[str]:
    for tag in tags:
        el = item.find(tag, NAMESPACES)
        if el is not None and el.text:
            cleaned = _clean_text(el.text)
            if cleaned:
                return cleaned
    return None


def _parse_pub_date(raw_date: Optional[str]) -> Optional[datetime]:
    if not raw_date:
        return None
    try:
        return parsedate_to_datetime(raw_date)
    except (TypeError, ValueError):
        return None


def _extract_external_id(guid: Optional[str], link: Optional[str], title: str) -> str:
    candidate = guid or link or title
    post_id_match = re.search(r"[?&]p=(\d+)", candidate)
    if post_id_match:
        return post_id_match.group(1)
    return hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:24]


def fetch_unc_informatica_opportunities(timeout: float = 30.0) -> list[OpportunityCreate]:
    headers = {
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    }

    with curl_requests.Session(impersonate="chrome", timeout=timeout, headers=headers) as client:
        res = client.get(UNC_INFORMATICA_FEED_URL)
        res.raise_for_status()

    root = ET.fromstring(res.text)
    items = root.findall(".//channel/item")

    opportunities: list[OpportunityCreate] = []
    seen_ids: set[str] = set()

    for item in items:
        title = _find_first_text(item, ["title"])
        link = _find_first_text(item, ["link"])
        guid = _find_first_text(item, ["guid"])

        if not title or not link:
            continue

        external_id = _extract_external_id(guid, link, title)
        if external_id in seen_ids:
            continue
        seen_ids.add(external_id)

        hiring_org = _find_first_text(item, ["job_listing:company", "dc:creator"])
        location = _find_first_text(item, ["job_listing:location"]) or "Córdoba, Argentina"
        employment_type = _find_first_text(item, ["job_listing:job_type"])
        pub_date_raw = _find_first_text(item, ["pubDate"])
        published_at = _parse_pub_date(pub_date_raw)

        categories = [
            _clean_text(cat.text)
            for cat in item.findall("category")
            if cat.text and _clean_text(cat.text)
        ]
        department = " / ".join(categories) if categories else "Pasantías / Bolsa de Trabajo"

        raw_html = _find_first_text(item, ["content:encoded", "description"])
        description = _html_to_text(raw_html)

        full_title = f"{title} ({hiring_org})" if hiring_org else title

        raw_data = {
            "feed_url": UNC_INFORMATICA_FEED_URL,
            "guid": guid,
            "link": link,
            "raw_title": title,
            "hiring_organization": hiring_org,
            "location": location,
            "employment_type": employment_type,
            "categories": categories,
            "pub_date": pub_date_raw,
            "description_html": raw_html,
        }

        opportunities.append(
            OpportunityCreate(
                company="UNC Informática",
                external_id=external_id,
                title=full_title,
                location=location,
                department=department,
                employment_type=employment_type,
                description=description,
                application_url=link,
                published_at=published_at,
                raw_data=raw_data,
            )
        )

    return opportunities