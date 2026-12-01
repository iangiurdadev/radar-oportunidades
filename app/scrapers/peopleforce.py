import re
import time
from typing import Any, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag
from curl_cffi import requests as curl_requests

from app.schemas.opportunity import OpportunityCreate

VACANCY_ID_PATTERN = re.compile(r"/careers/v/(\d+)(?:-[^/?#]+)?(?:$|[/?#])", re.IGNORECASE)


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned if cleaned else None


def _extract_card_data(anchor: Tag) -> dict[str, Optional[str]]:
    title = _clean_text(anchor.get_text(" ", strip=True))

    # En PeopleForce el <a> tiene tw-stretched-link dentro del div de la tarjeta
    card = anchor.find_parent("div", class_="tw-relative") or anchor.parent
    location: Optional[str] = None

    if isinstance(card, Tag):
        loc_icon = card.select_one("i.fa-map-marker-alt")
        if loc_icon and loc_icon.parent:
            location = _clean_text(loc_icon.parent.get_text(" ", strip=True))

    return {
        "title": title,
        "location": location,
    }


def _parse_detail_description(detail_html: str) -> tuple[Optional[str], Optional[str]]:
    soup = BeautifulSoup(detail_html, "html.parser")

    # Buscamos el bloque principal de contenido evitando nav/footer/form
    for unwanted in soup.select("nav, footer, header, script, style"):
        unwanted.decompose()

    container = soup.select_one("main") or soup.select_one("div.tw-container") or soup.body
    if container is None:
        return None, None

    description_html = str(container)
    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in container.get_text(separator="\n").splitlines()
    ]
    cleaned_lines = [line for line in lines if line]
    description_text = "\n".join(cleaned_lines) if cleaned_lines else None
    return description_text, description_html


def fetch_peopleforce_opportunities(
    company_name: str,
    base_url: str,
    careers_path: str = "/careers",
    timeout: float = 30.0,
    detail_delay_seconds: float = 0.25,
) -> list[OpportunityCreate]:
    normalized_base = base_url.rstrip("/")
    normalized_path = "/" + careers_path.lstrip("/")
    jobs_list_url = f"{normalized_base}{normalized_path}"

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
        results_container = soup.select_one("#results") or soup
        anchors = results_container.select('a[href*="/careers/v/"]')

        for anchor in anchors:
            raw_href = (anchor.get("href") or "").strip()
            if not raw_href:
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

            card_data = _extract_card_data(anchor)
            title = card_data["title"]
            if not title:
                continue

            if detail_delay_seconds > 0:
                time.sleep(detail_delay_seconds)

            description_text: Optional[str] = None
            description_html: Optional[str] = None

            try:
                detail_res = client.get(full_url)
                detail_res.raise_for_status()
                description_text, description_html = _parse_detail_description(detail_res.text)
            except Exception:
                # Si falla algún detalle puntual, mantenemos la vacante con los datos de la tarjeta
                pass

            raw_data: dict[str, Any] = {
                "source_portal": normalized_base,
                "external_id": external_id,
                "url": full_url,
                "title": title,
                "location": card_data["location"],
                "description_html": description_html,
            }

            opportunities.append(
                OpportunityCreate(
                    company=company_name,
                    external_id=external_id,
                    title=title,
                    location=card_data["location"],
                    department=None,
                    employment_type=None,
                    description=description_text,
                    application_url=full_url,
                    published_at=None,
                    raw_data=raw_data,
                )
            )

    return opportunities


def fetch_kunan_opportunities() -> list[OpportunityCreate]:
    return fetch_peopleforce_opportunities(
        company_name="Kunan",
        base_url="https://kunan.peopleforce.io",
        careers_path="/careers",
    )