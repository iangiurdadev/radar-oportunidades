from datetime import datetime, timezone
from app.database.connection import get_db_session, init_db
from app.database.models import ScrapingRun
from app.scrapers.naranjax import fetch_naranjax_opportunities
from app.services.opportunity_service import sync_opportunities

COMPANY_NAME = "Naranja X"


def run_naranjax_pipeline() -> None:
    init_db()
    started_at = datetime.now(timezone.utc)

    # 1. Registrar inicio de ejecución en transacción independiente
    with get_db_session() as db:
        run = ScrapingRun(
            company=COMPANY_NAME,
            started_at=started_at,
            status="running",
        )
        db.add(run)
        db.flush()
        run_id = run.id

    # 2. Extraer y sincronizar; si falla, no se altera el estado de opportunities
    try:
        items = fetch_naranjax_opportunities()

        with get_db_session() as db:
            run = db.get(ScrapingRun, run_id)
            stats = sync_opportunities(
                db=db,
                company=COMPANY_NAME,
                scraped_items=items,
                run=run,
            )

        print(
            f"[OK] {COMPANY_NAME} | Encontradas: {stats['found']} | "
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
        print(f"[ERROR] Falló la extracción de {COMPANY_NAME}: {exc}")
        raise


if __name__ == "__main__":
    run_naranjax_pipeline()