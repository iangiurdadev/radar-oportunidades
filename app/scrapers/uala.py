import html
import json
import re
from typing import Any, Optional

from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests

from app.schemas.opportunity import OpportunityCreate

UALA_CAREERS_URL = "https://www.ua.la/sumate"


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    unescaped = html.unescape(str(value))
    cleaned = re.sub(r"\s+", " ", unescaped).strip()
    return cleaned if cleaned else None


def _html_to_text(html_content: Optional[str]) -> Optional[str]:
    if not html_content:
        return None
    unescaped = html.unescape(str(html_content))
    soup = BeautifulSoup(unescaped, "html.parser")
    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in soup.get_text(separator="\n").splitlines()
    ]
    cleaned_lines = [line for line in lines if line]
    return "\n".join(cleaned_lines) if cleaned_lines else None


def _format_location(position: dict[str, Any]) -> Optional[str]:
    site = _clean_text(position.get("site"))
    country = _clean_text(position.get("country"))

    parts: list[str] = []
    for part in (site, country):
        if part and part.lower() not in {p.lower() for p in parts}:
            parts.append(part)

    return ", ".join(parts) if parts else None


def _build_full_description(position: dict[str, Any]) -> Optional[str]:
    sections: list[str] = []

    desc_text = _html_to_text(position.get("description"))
    if desc_text:
        sections.append(desc_text)

    optional_blocks = [
        ("Responsabilidades", position.get("responsibilities")),
        ("Requisitos", position.get("requirements")),
        ("Beneficios", position.get("benefits")),
    ]
    for heading, raw_html in optional_blocks:
        block_text = _html_to_text(raw_html)
        if block_text:
            sections.append(f"{heading}:\n{block_text}")

    return "\n\n".join(sections) if sections else None


def _extract_positions_from_next_data(page_html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(page_html, "html.parser")
    script_tag = soup.find("script", id="__NEXT_DATA__")
    if not script_tag or not script_tag.string:
        raise ValueError("No se encontró el bloque __NEXT_DATA__ en el portal de Ualá.")

    next_data = json.loads(script_tag.string)
    components: list[dict[str, Any]] = (
        next_data.get("props", {})
        .get("pageProps", {})
        .get("page", {})
        .get("components", [])
    )

    for component in components:
        if component.get("componentName") == "SumateGrid" or isinstance(component.get("positions"), list):
            positions = component.get("positions")
            if isinstance(positions, list):
                return positions

    raise ValueError("No se encontró el componente SumateGrid con posiciones dentro de __NEXT_DATA__.")


def fetch_uala_opportunities(timeout: float = 30.0) -> list[OpportunityCreate]:
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    }

    with curl_requests.Session(impersonate="chrome", timeout=timeout, headers=headers) as client:
        res = client.get(UALA_CAREERS_URL)
        res.raise_for_status()

    raw_positions = _extract_positions_from_next_data(res.text)

    opportunities: list[OpportunityCreate] = []
    seen_ids: set[str] = set()

    for pos in raw_positions:
        external_id = _clean_text(pos.get("id"))
        if not external_id or external_id in seen_ids:
            continue
        seen_ids.add(external_id)

        title = _clean_text(pos.get("title"))
        if not title:
            continue

        location_str = _format_location(pos)
        department = _clean_text(pos.get("department"))
        description = _build_full_description(pos)
        application_url = (
            _clean_text(pos.get("applyUrl"))
            or f"{UALA_CAREERS_URL}/{external_id}"
        )

        opportunities.append(
            OpportunityCreate(
                company="Ualá",
                external_id=external_id,
                title=title,
                location=location_str,
                department=department,
                employment_type=None,
                description=description,
                application_url=application_url,
                published_at=None,
                raw_data=pos,
            )
        )

    return opportunities