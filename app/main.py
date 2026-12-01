import time
import traceback
from datetime import datetime, timezone
from typing import Callable

from app.database.connection import get_db_session, init_db
from app.database.models import ScrapingRun
from app.schemas.opportunity import OpportunityCreate
from app.scrapers.bbva import fetch_bbva_opportunities
from app.scrapers.direcciona import fetch_direcciona_opportunities
from app.scrapers.naranjax import fetch_naranjax_opportunities
from app.scrapers.patagonia import fetch_bancopatagonia_opportunities
from app.scrapers.peopleforce import fetch_kunan_opportunities
from app.scrapers.prex import fetch_prex_opportunities
from app.scrapers.uala import fetch_uala_opportunities
from app.scrapers.unc_informatica import fetch_unc_informatica_opportunities
from app.services.opportunity_service import sync_opportunities


def run_scraper_pipeline(
    company_name: str,
    fetcher: Callable[[], list[OpportunityCreate]],
) -> dict:
    started_at = datetime.now(timezone.utc)
    t0 = time.perf_counter()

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
        found = len(items)

        with get_db_session() as db:
            run = db.get(ScrapingRun, run_id)
            stats = sync_opportunities(
                db=db,
                company=company_name,
                scraped_items=items,
                run=run,
            )
            if run:
                run.finished_at = datetime.now(timezone.utc)
                run.status = "warning" if found == 0 else "success"
                if found == 0:
                    run.error_message = "0 vacantes encontradas (posible cambio de selector/API)"

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        final_status = "warning" if found == 0 else "success"
        tag = "WARN" if found == 0 else "OK"

        print(
            f"[{tag}] {company_name} ({elapsed_ms}ms) | Encontradas: {stats['found']} | "
            f"Nuevas: {stats['new']} | Actualizadas: {stats['updated']} | "
            f"Desactivadas: {stats['deactivated']}"
        )
        return {
            "company": company_name,
            "status": final_status,
            "found": stats["found"],
            "elapsed_ms": elapsed_ms,
            "detail": "0 vacantes encontradas" if found == 0 else "",
        }

    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        short_tb = "".join(traceback.format_exc(limit=3)).strip()

        with get_db_session() as db:
            run = db.get(ScrapingRun, run_id)
            if run:
                run.finished_at = datetime.now(timezone.utc)
                run.status = "failed"
                run.error_message = f"{type(exc).__name__}: {exc}\n{short_tb}"

        print(f"[ERROR] {company_name} ({elapsed_ms}ms): {type(exc).__name__}: {exc}")
        return {
            "company": company_name,
            "status": "failed",
            "found": 0,
            "elapsed_ms": elapsed_ms,
            "detail": f"{type(exc).__name__}: {exc}",
        }


def _print_monitor_summary(results: list[dict]) -> None:
    ok_count = sum(1 for r in results if r["status"] == "success")
    warn_list = [r for r in results if r["status"] == "warning"]
    fail_list = [r for r in results if r["status"] == "failed"]

    print("\n--- Monitor de Scrapers ---")
    print(f"OK: {ok_count} | Warnings (0 ofertas): {len(warn_list)} | Fallidos: {len(fail_list)}")
    for item in warn_list + fail_list:
        print(f"  - [{item['status'].upper()}] {item['company']} ({item['elapsed_ms']}ms): {item['detail']}")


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
    results = [run_scraper_pipeline(company_name, fetcher) for company_name, fetcher in pipelines]
    _print_monitor_summary(results)


if __name__ == "__main__":
    run_all()