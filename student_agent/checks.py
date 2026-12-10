import json
import math
import re

from student_agent.textutil import has_arabic, looks_garbled

MAX_SENTENCES = 6          # the prompt asks for 2 to 4: a little slack
NUMBER_TOLERANCE = 0.051   # tool values are rounded to one or two decimals

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
WEEK_LABEL = re.compile(r"(?:Week|week|الأسبوع|أسبوع)\s*\d+")
CODE_NAME = re.compile(r"\b[A-Z]{2,}(?:_[A-Z]+)+\b|\bTOTAL\b")
LEVEL_WORD = re.compile(r"\b(?:LOW|MEDIUM|HIGH|UNKNOWN|RANGE)\b")
SNAKE_NAME = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")
INTERNAL_WORDS = ("snapshot", "tool call", "binding rule")
TITLE_NAMES = ("Trend Down", "Low Attendance", "High Final Requirement", "Absence Streak",
               "Pass Impossible", "Exam Bar Risk")
UNSUPPORTED_SOURCES = ("portal", "registrar", "بوابة", "السجل الأكاديمي")
CERTAINTY_WORDS = ("definitely", "certainly", "guarantee", "مضمون")
GENDERED_ARABIC = ("حابب", "حابة", "عايز", "عايزة", "محتاج", "محتاجة", "قول لي", "قولي لي")


def _numbers(text):
    return [float(match) for match in NUMBER.findall(text.translate(ARABIC_DIGITS))]


def allowed_numbers(question, tool_results):
    """Every number the reply may use: the question, the tool results, and weeks from days."""
    allowed = set(_numbers(question))
    for result in tool_results:
        allowed.update(_numbers(result))
        for days in re.findall(r"days_to_final[\"']?:\s*(\d+)", result):
            days = int(days)
            allowed.update({round(days / 7), days // 7, math.ceil(days / 7)})
    return allowed


def check_numbers(reply, question, tool_results):
    """Every number in the reply must come from the question or from a tool result."""
    allowed = allowed_numbers(question, tool_results)
    text = WEEK_LABEL.sub(" ", reply.translate(ARABIC_DIGITS))
    failures = []
    for value in _numbers(text):
        if not any(abs(value - known) <= NUMBER_TOLERANCE for known in allowed):
            message = f"number not in any tool result: {value:g}"
            if message not in failures:
                failures.append(message)
    return failures


def check_internal_names(reply):
    lowered = reply.lower()
    found = set(CODE_NAME.findall(reply)) | set(SNAKE_NAME.findall(reply))
    found |= set(LEVEL_WORD.findall(reply))
    found |= {name for name in TITLE_NAMES if name in reply}
    found |= {word for word in INTERNAL_WORDS if word in lowered}
    return [f"internal name shown: {name}" for name in sorted(found)]


def check_unsupported_sources(reply):
    lowered = reply.lower()
    return [f"names a source no tool mentions: {w}" for w in UNSUPPORTED_SOURCES if w in lowered]


def check_certainty(reply, tool_results):
    if "PASS_GUARANTEED" in " ".join(tool_results):
        return []
    lowered = reply.lower()
    return [f"sounds certain without PASS_GUARANTEED: {w}" for w in CERTAINTY_WORDS if w in lowered]


def check_gender(reply, question):
    if not has_arabic(question):
        return []
    return [f"gendered Arabic wording: {w}" for w in GENDERED_ARABIC if w in reply]


def check_language(reply, question):
    if has_arabic(question):
        return [] if has_arabic(reply) else ["answered in English to an Arabic question"]
    return ["answered in Arabic to an English question"] if has_arabic(reply) else []


def check_garbled(reply):
    return ["the answer is garbled"] if looks_garbled(reply) else []


def check_length(reply):
    text = re.sub(r"(?<=\d)\.(?=\d)", "", reply)
    sentences = [part for part in re.split(r"[.!?؟\n]+", text) if part.strip()]
    if len(sentences) > MAX_SENTENCES:
        return [f"too long: {len(sentences)} sentences"]
    return []


def _plan_texts(tool_results):
    texts = []
    for result in tool_results:
        try:
            data = json.loads(result)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("plan_text"):
            texts.append(data["plan_text"])
    return texts


def _flatten(text):
    """Ignore markdown bullets, bold marks, line breaks and look-alike hyphens when comparing."""
    text = text.replace("**", "").replace("\u2011", "-").replace("\u2013", "-")
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.MULTILINE)
    return " ".join(text.split())


def check_plan_copied(reply, tool_results):
    failures = []
    for plan_text in _plan_texts(tool_results):
        if _flatten(plan_text) not in _flatten(reply):
            failures.append("the plan was not copied exactly from the tool")
    return failures


def check_gaps_mentioned(reply, tool_results):
    text = " ".join(tool_results)
    failures = []
    if "MIDTERM_NOT_RECORDED" in text and not re.search(r"midterm|ميد", reply, re.IGNORECASE):
        failures.append("the missing midterm was not mentioned")
    if "COURSE_TOTAL_MISMATCH" in text and not re.search(r"add up|total|مجموع", reply, re.IGNORECASE):
        failures.append("the course-total problem was not mentioned")
    return failures


def check_tools(tools_used, any_of=(), forbidden=()):
    failures = []
    if any_of and not set(tools_used) & set(any_of):
        failures.append(f"expected one of {sorted(any_of)}, used {list(tools_used)}")
    for tool in forbidden:
        if tool in tools_used:
            failures.append(f"must not use {tool}")
    return failures


def check_reply(question, reply, tools_used, tool_results, any_of=(), forbidden=()):
    """All the checks on one answer. An empty list means it passed."""
    failures = []
    failures += check_tools(tools_used, any_of, forbidden)
    failures += check_garbled(reply)
    failures += check_numbers(reply, question, tool_results)
    failures += check_internal_names(reply)
    failures += check_unsupported_sources(reply)
    failures += check_certainty(reply, tool_results)
    failures += check_gender(reply, question)
    failures += check_language(reply, question)
    failures += check_gaps_mentioned(reply, tool_results)
    failures += check_plan_copied(reply, tool_results)
    if "get_study_plan_outline" not in tools_used:
        failures += check_length(reply)
    return failures