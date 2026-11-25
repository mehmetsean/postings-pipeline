import re
from typing import Any

from postings_pipeline.normalize import clean_text

REMOTE = re.compile(r"Work mode: (onsite|hybrid|remote)\.")
LEVEL = re.compile(r"Level: (intern|junior|mid|senior|staff|lead)\.", re.IGNORECASE)
YEARS = re.compile(r"Requires (\d{1,2})\+ years of experience\.")
SKILLS = re.compile(r"Skills: ([^.]{1,400})\.")
SALARY = re.compile(
    r"Salary: ([$€£])(\d{1,9}(?:,\d{3})*) to [$€£](\d{1,9}(?:,\d{3})*) per year\."
)
SIGNS = {"$": "USD", "€": "EUR", "£": "GBP"}


def regex_extract(text: str) -> dict[str, Any]:
    clean = clean_text(text)
    found: dict[str, Any] = {
        "remote_policy": None,
        "seniority": None,
        "salary_min": None,
        "salary_max": None,
        "currency": "USD",
        "skills": [],
        "years_experience": None,
    }
    remote = REMOTE.search(clean)
    if remote:
        found["remote_policy"] = remote.group(1)
    level = LEVEL.search(clean)
    if level:
        found["seniority"] = level.group(1).lower()
    years = YEARS.search(clean)
    if years:
        found["years_experience"] = int(years.group(1))
    skills = SKILLS.search(clean)
    if skills:
        names = [name.strip().lower() for name in skills.group(1).split(",")]
        found["skills"] = sorted({name for name in names if name})
    salary = SALARY.search(clean)
    if salary:
        found["currency"] = SIGNS[salary.group(1)]
        found["salary_min"] = int(salary.group(2).replace(",", ""))
        found["salary_max"] = int(salary.group(3).replace(",", ""))
    return found
