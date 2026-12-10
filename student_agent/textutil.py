import re

PLAN_PLACEHOLDER = "[[PLAN]]"

# Signs that the model's own reasoning or an apology leaked into the answer.
GARBLE_PHRASES = (
    "we need to answer",
    "provide concise answer",
    "response got garbled",
    "formatting issue",
)


def has_arabic(text):
    return any("\u0600" <= ch <= "\u06FF" for ch in text)


def looks_garbled(text):
    """True when an answer fell apart: lines of dots only, or reasoning leaking into it."""
    lowered = text.lower()
    if any(phrase in lowered for phrase in GARBLE_PHRASES):
        return True
    filler_lines = [
        line for line in text.splitlines()
        if line.strip() and not re.search(r"\w", line)
    ]
    return len(filler_lines) >= 3


def fill_plan(text, plan_text):
    """Put the plan, exactly as the tool wrote it, where the model left the placeholder."""
    if PLAN_PLACEHOLDER in text:
        return text.replace(PLAN_PLACEHOLDER, plan_text)
    return f"{text.rstrip()}\n\n{plan_text}"   # the model forgot the placeholder


def strip_placeholder(text):
    """No plan was produced in this turn, so a placeholder must not reach the student."""
    return text.replace(PLAN_PLACEHOLDER, "").strip()