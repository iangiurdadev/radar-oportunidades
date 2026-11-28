from datetime import datetime, timezone
from sqlalchemy import select, update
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


def sync_opportunities(
    db: Session,
    company: str,
    scraped_items: list[OpportunityCreate],
    run: ScrapingRun,
) -> dict[str, int]:
    run_timestamp = _utcnow()
    new_count = 0
    updated_count = 0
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
                    raw_data=item.raw_data,
                )
            )
            new_count += 1
        else:
            changed = (
                _has_changed(existing, item, clean_title, clean_location, is_intern)
                or not existing.is_active
            )
            existing.title = clean_title
            existing.location = clean_location
            existing.department = item.department
            existing.employment_type = item.employment_type
            existing.description = item.description
            existing.application_url = item.application_url
            existing.published_at = item.published_at
            existing.raw_data = item.raw_data
            existing.last_seen_at = run_timestamp
            existing.is_active = True
            existing.is_internship = is_intern

            if changed:
                updated_count += 1

    # Desactivar únicamente las vacantes que dejaron de aparecer o quedaron fuera de filtro
    deactivate_stmt = (
        update(Opportunity)
        .where(
            Opportunity.company == company,
            Opportunity.is_active.is_(True),
            Opportunity.external_id.notin_(seen_external_ids) if seen_external_ids else True,
        )
        .values(is_active=False)
    )
    deactivated_result = db.execute(deactivate_stmt)

    run.finished_at = _utcnow()
    run.found_count = len(scraped_items)
    run.new_count = new_count
    run.updated_count = updated_count
    run.status = "success"

    return {
        "found": len(scraped_items),
        "new": new_count,
        "updated": updated_count,
        "deactivated": deactivated_result.rowcount or 0,
    }