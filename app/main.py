from datetime import datetime, timezone
from typing import Callable

from app.database.connection import get_db_session, init_db
from app.database.models import ScrapingRun
from app.schemas.opportunity import OpportunityCreate
from app.scrapers.bbva import fetch_bbva_opportunities
from app.scrapers.naranjax import fetch_naranjax_opportunities
from app.scrapers.patagonia import fetch_bancopatagonia_opportunities
from app.scrapers.prex import fetch_prex_opportunities
from app.services.opportunity_service import sync_opportunities
from app.scrapers.direcciona import fetch_direcciona_opportunities
from app.scrapers.uala import fetch_uala_opportunities
from app.scrapers.unc_informatica import fetch_unc_informatica_opportunities
from app.scrapers.peopleforce import fetch_kunan_opportunities

def run_scraper_pipeline(
    company_name: str,
    fetcher: Callable[[], list[OpportunityCreate]],
) -> None:
    started_at = datetime.now(timezone.utc)

    with get_db_session() as db:
        run = ScrapingRun(
            company=company_name,
            started_at=started_at,
            status="running",
        )
        db.add(run)
        db.flush()
        run_id = run.id

    try:
        items = fetcher()

        with get_db_session() as db:
            run = db.get(ScrapingRun, run_id)
            stats = sync_opportunities(
                db=db,
                company=company_name,
                scraped_items=items,
                run=run,
            )

        print(
            f"[OK] {company_name} | Encontradas: {stats['found']} | "
            f"Nuevas: {stats['new']} | Actualizadas: {stats['updated']} | "
            f"Desactivadas: {stats['deactivated']}"
        )

    except Exception as exc:
        with get_db_session() as db:
            run = db.get(ScrapingRun, run_id)
            if run:
                run.finished_at = datetime.now(timezone.utc)
                run.status = "failed"
                run.error_message = str(exc)
        print(f"[ERROR] Falló la extracción de {company_name}: {exc}")


def run_all() -> None:
    init_db()
    pipelines: list[tuple[str, Callable[[], list[OpportunityCreate]]]] = [
        ("Naranja X", fetch_naranjax_opportunities),
        ("BBVA", fetch_bbva_opportunities),
        ("Banco Patagonia", fetch_bancopatagonia_opportunities),
        ("Prex", fetch_prex_opportunities),
        ("Direcciona", fetch_direcciona_opportunities),
        ("Ualá", fetch_uala_opportunities),
        ("UNC Informática", fetch_unc_informatica_opportunities),
        ("Kunan", fetch_kunan_opportunities),
    ]
    for company_name, fetcher in pipelines:
        run_scraper_pipeline(company_name, fetcher)


if __name__ == "__main__":
    run_all()
