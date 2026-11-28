from app.schemas.opportunity import OpportunityCreate
from app.scrapers.hiringroom import fetch_hiringroom_opportunities


def fetch_bancopatagonia_opportunities(
    timeout: float = 30.0,
    detail_delay_seconds: float = 0.25,
) -> list[OpportunityCreate]:
    return fetch_hiringroom_opportunities(
        company_name="Banco Patagonia",
        base_url="https://bancopatagonia.hiringroom.com",
        timeout=timeout,
        detail_delay_seconds=detail_delay_seconds,
    )