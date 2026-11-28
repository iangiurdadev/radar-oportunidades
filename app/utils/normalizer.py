import re
from typing import Optional

LOCATION_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"c[oó]?rd[oó]?ba", re.I), "Córdoba, Argentina"),
    (re.compile(r"caba|capital federal|buenos aires|bs\.?\s*as", re.I), "Buenos Aires, Argentina"),
    (re.compile(r"rosario|santa fe", re.I), "Santa Fe, Argentina"),
    (re.compile(r"mendoza", re.I), "Mendoza, Argentina"),
    (re.compile(r"remoto|remote|anywhere", re.I), "Remoto"),
    (re.compile(r"^argentina$", re.I), "Argentina (Nacional / Remoto)"),
]

TITLE_EXPANSIONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bjr\.?\b", re.I), "Junior"),
    (re.compile(r"\bssr\.?\b", re.I), "Semi Senior"),
    (re.compile(r"\bsr\.?\b", re.I), "Senior"),
]


INTERNSHIP_PATTERN = re.compile(
    r"\b("
    r"pasant[ií]as?|pasantes?|"
    r"interns?|internships?|"
    r"trainees?|"
    r"j[oó]ven(?:es)?\s+profesional(?:es)?|"
    r"academias?|bootcamps?|semilleros?|becari[oa]s?"
    r")\b",
    re.I,
)


def detect_is_internship(
    title: str,
    description: Optional[str] = None,
    department: Optional[str] = None,
    employment_type: Optional[str] = None,
) -> bool:
    combined = " ".join(
        part for part in (title, department, employment_type, description) if part
    )
    return bool(INTERNSHIP_PATTERN.search(combined))


def normalize_location(raw_location: Optional[str]) -> str:
    if not raw_location:
        return "Sin especificar"
    cleaned = re.sub(r"\s+", " ", raw_location).strip()
    for pattern, canonical in LOCATION_RULES:
        if pattern.search(cleaned):
            return canonical
    return cleaned


def normalize_title(raw_title: str) -> str:
    title = re.sub(r"\s+", " ", raw_title).strip()
    for pattern, replacement in TITLE_EXPANSIONS:
        title = pattern.sub(replacement, title)
    return title