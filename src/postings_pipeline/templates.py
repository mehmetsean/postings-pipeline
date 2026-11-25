SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}


def join_and(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def remote_sentence(family: str, policy: str) -> str:
    if family == "A":
        return f"Work mode: {policy}."
    held_out = {
        "remote": "You can work from anywhere you like.",
        "hybrid": "You split your week between home and our office.",
        "onsite": "You work from our office every day.",
    }
    return held_out[policy]


def seniority_sentence(family: str, level: str) -> str:
    if family == "A":
        return f"Level: {level.capitalize()}."
    article = "an" if level[0] in "aeiou" else "a"
    return f"This is {article} {level}-level position."


def years_sentence(family: str, years: int | None) -> str | None:
    if years is None:
        return None
    if family == "A":
        return f"Requires {years}+ years of experience."
    return f"You bring at least {years} years of hands-on work."


def skills_sentence(family: str, skills: list[str]) -> str:
    if family == "A":
        return f"Skills: {', '.join(skills)}."
    names = [s.capitalize() for s in skills]
    return f"You know your way around {join_and(names)}."


def salary_sentence(
    family: str, low: int | None, high: int | None, currency: str
) -> str | None:
    if low is None or high is None:
        return None
    if family == "A":
        sign = SYMBOLS[currency]
        return f"Salary: {sign}{low:,} to {sign}{high:,} per year."
    return f"The pay band is {low // 1000}k to {high // 1000}k {currency} a year."
