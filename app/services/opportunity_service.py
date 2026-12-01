from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Opportunity, ScrapingRun
from app.schemas.opportunity import OpportunityCreate
from app.utils.normalizer import (
    detect_is_internship,
    is_relevant_opportunity,
    normalize_location,
    normalize_title,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _has_changed(
    existing: Opportunity,
    incoming: OpportunityCreate,
    normalized_title: str,
    normalized_location: str,
    is_internship: bool,
) -> bool:
    tracked_pairs = [
        (existing.title, normalized_title),
        (existing.location, normalized_location),
        (existing.department, incoming.department),
        (existing.employment_type, incoming.employment_type),
        (existing.description, incoming.description),
        (existing.application_url, incoming.application_url),
        (existing.published_at, incoming.published_at),
        (existing.is_internship, is_internship),
    ]
    return any(old != new for old, new in tracked_pairs)


def _with_lifecycle_meta(
    raw_data: dict | None,
    status: str,
    missed_runs: int,
) -> dict:
    base = dict(raw_data) if isinstance(raw_data, dict) else {}
    base["availability_status"] = status
    base["missed_runs"] = missed_runs
    return base


def sync_opportunities(
    db: Session,
    company: str,
    scraped_items: list[OpportunityCreate],
    run: ScrapingRun,
) -> dict[str, int]:
    run_timestamp = _utcnow()
    new_count = 0
    updated_count = 0
    not_found_count = 0
    deactivated_count = 0
    seen_external_ids: set[str] = set()

    for item in scraped_items:
        if not item.external_id:
            continue

        clean_title = normalize_title(item.title)
        clean_location = normalize_location(item.location)

        if not is_relevant_opportunity(clean_title, clean_location):
            continue

        seen_external_ids.add(item.external_id)

        is_intern = detect_is_internship(
            title=clean_title,
            description=item.description,
            department=item.department,
            employment_type=item.employment_type,
        )

        stmt = select(Opportunity).where(
            Opportunity.company == company,
            Opportunity.external_id == item.external_id,
        )
        existing = db.execute(stmt).scalar_one_or_none()

        if existing is None:
            db.add(
                Opportunity(
                    company=company,
                    external_id=item.external_id,
                    title=clean_title,
                    location=clean_location,
                    department=item.department,
                    employment_type=item.employment_type,
                    description=item.description,
                    application_url=item.application_url,
                    published_at=item.published_at,
                    first_seen_at=run_timestamp,
                    last_seen_at=run_timestamp,
                    is_active=True,
                    is_internship=is_intern,
                    raw_data=_with_lifecycle_meta(
                        item.raw_data, status="active", missed_runs=0
                    ),
                )
            )
            new_count += 1
        else:
            prev_raw = existing.raw_data if isinstance(existing.raw_data, dict) else {}
            prev_status = prev_raw.get("availability_status")
            changed = (
                _has_changed(existing, item, clean_title, clean_location, is_intern)
                or not existing.is_active
                or prev_status == "not_found"
            )
            existing.title = clean_title
            existing.location = clean_location
            existing.department = item.department
            existing.employment_type = item.employment_type
            existing.description = item.description
            existing.application_url = item.application_url
            existing.published_at = item.published_at
            existing.raw_data = _with_lifecycle_meta(
                item.raw_data, status="active", missed_runs=0
            )
            existing.last_seen_at = run_timestamp
            existing.is_active = True
            existing.is_internship = is_intern

            if changed:
                updated_count += 1

    # Segunda oportunidad: solo si hubo IDs vistos en esta corrida
    if seen_external_ids:
        candidates_stmt = select(Opportunity).where(
            Opportunity.company == company,
            Opportunity.is_active.is_(True),
            Opportunity.external_id.notin_(seen_external_ids),
        )
        candidates = db.execute(candidates_stmt).scalars().all()

        for opp in candidates:
            meta = opp.raw_data if isinstance(opp.raw_data, dict) else {}
            prev_missed = int(meta.get("missed_runs", 0) or 0)
            new_missed = prev_missed + 1

            if new_missed == 1:
                # Primera ausencia: queda en estado intermedio "not_found" (sigue activa)
                opp.raw_data = _with_lifecycle_meta(
                    meta, status="not_found", missed_runs=1
                )
                opp.is_active = True
                not_found_count += 1
            else:
                # Segunda ausencia consecutiva: pasa a inactiva
                opp.raw_data = _with_lifecycle_meta(
                    meta, status="inactive", missed_runs=new_missed
                )
                opp.is_active = False
                deactivated_count += 1

    run.finished_at = _utcnow()
    run.found_count = len(scraped_items)
    run.new_count = new_count
    run.updated_count = updated_count
    run.status = "success"

    return {
        "found": len(scraped_items),
        "new": new_count,
        "updated": updated_count,
        "not_found": not_found_count,
        "deactivated": deactivated_count,
    }