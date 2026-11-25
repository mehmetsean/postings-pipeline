PROMPT_VERSION = "v1"

FIELDS_TEXT = """Read the job posting and answer with one JSON object and nothing else.
Keys:
- remote_policy: "onsite", "hybrid" or "remote"
- seniority: "intern", "junior", "mid", "senior", "staff" or "lead"
- salary_min: whole number per year, or null
- salary_max: whole number per year, or null
- currency: "USD", "EUR" or "GBP" (use "USD" when there is no salary)
- skills: list of lowercase skill names
- years_experience: whole number of years, or null
Give both salary values or neither. salary_min must not be above salary_max.
"""


def build_prompt(text: str) -> str:
    return f"{FIELDS_TEXT}\nPosting:\n{text}\n"


def retry_prompt(first_prompt: str, error: str) -> str:
    return (
        f"{first_prompt}\nYour last answer was rejected.\n"
        f"Problem: {error}\nAnswer again with one corrected JSON object.\n"
    )
