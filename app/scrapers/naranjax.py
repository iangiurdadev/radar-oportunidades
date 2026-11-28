import hashlib
from email.utils import parsedate_to_datetime
from typing import Optional
import xml.etree.ElementTree as ET

import httpx
from bs4 import BeautifulSoup

from app.schemas.opportunity import OpportunityCreate

RSS_URL = "https://naranjax.na.teamtailor.com/jobs.rss"
TT_NS = {"tt": "https://teamtailor.com/locations"}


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


def _parse_locations(item: ET.Element) -> tuple[Optional[str], list[dict[str, Optional[str]]]]:
    locations_raw: list[dict[str, Optional[str]]] = []
    formatted_parts: list[str] = []

    for loc in item.findall("tt:locations/tt:location", TT_NS):
        loc_dict = {
            "name": _clean_text(loc.findtext("tt:name", default=None, namespaces=TT_NS)),
            "address": _clean_text(loc.findtext("tt:address", default=None, namespaces=TT_NS)),
            "zip": _clean_text(loc.findtext("tt:zip", default=None, namespaces=TT_NS)),
            "city": _clean_text(loc.findtext("tt:city", default=None, namespaces=TT_NS)),
            "country": _clean_text(loc.findtext("tt:country", default=None, namespaces=TT_NS)),
        }
        locations_raw.append(loc_dict)

        parts = [p for p in (loc_dict["name"], loc_dict["city"], loc_dict["country"]) if p]
        if parts:
            # Evitar duplicar ciudad si ya viene en el nombre (ej. "Plaza Galicia - Buenos Aires")
            deduped: list[str] = []
            for p in parts:
                if not any(p.lower() in existing.lower() for existing in deduped):
                    deduped.append(p)
            formatted_parts.append(", ".join(deduped))

    location_str = " | ".join(formatted_parts) if formatted_parts else None
    return location_str, locations_raw


def fetch_naranjax_opportunities(timeout: float = 30.0) -> list[OpportunityCreate]:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; JobMarketCollector/1.0)",
        "Accept": "application/rss+xml, application/xml, text/xml",
    }

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        response = client.get(RSS_URL, headers=headers)
        response.raise_for_status()

    root = ET.fromstring(response.text)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("El feed RSS de Teamtailor no contiene el nodo <channel>.")

    opportunities: list[OpportunityCreate] = []

    for item in channel.findall("item"):
        title = _clean_text(item.findtext("title"))
        application_url = _clean_text(item.findtext("link"))
        if not title or not application_url:
            continue

        guid = _clean_text(item.findtext("guid"))
        pub_date_raw = _clean_text(item.findtext("pubDate"))
        published_at = parsedate_to_datetime(pub_date_raw) if pub_date_raw else None

        description_html = _clean_text(item.findtext("description"))
        description_text = _html_to_text(description_html)

        department = _clean_text(item.findtext("tt:department", default=None, namespaces=TT_NS))
        role = _clean_text(item.findtext("tt:role", default=None, namespaces=TT_NS))
        remote_status = _clean_text(item.findtext("remoteStatus"))
        location_str, locations_raw = _parse_locations(item)

        # Fallback determinístico si algún item no trajera <guid>
        external_id = guid or hashlib.sha256(f"Naranja X|{application_url}".encode()).hexdigest()

        raw_data = {
            "guid": guid,
            "title": title,
            "link": application_url,
            "pubDate": pub_date_raw,
            "remoteStatus": remote_status,
            "department": department,
            "role": role,
            "locations": locations_raw,
            "description_html": description_html,
            "raw_xml": ET.tostring(item, encoding="unicode"),
        }

        opportunities.append(
            OpportunityCreate(
                company="Naranja X",
                external_id=external_id,
                title=title,
                location=location_str,
                department=department,
                employment_type=remote_status,
                description=description_text,
                application_url=application_url,
                published_at=published_at,
                raw_data=raw_data,
            )
        )

    return opportunities