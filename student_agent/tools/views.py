from student_agent.config import PLAN_MAX_MISSING, PLAN_MAX_TOPICS, PLAN_MAX_WEEKS
from student_agent.tools.course_data import build_course_state

RISK_RANK = {"HIGH": 0, "RANGE": 1, "MEDIUM": 2, "UNKNOWN": 3, "LOW": 4}

POSITION_KEYS = {
    "OK": (
        "earned_so_far", "coursework_max", "required_in_final", "required_pct_of_final",
        "final_max", "final_min", "binding_rule", "pass_still_possible",
        "pending_assessments_weight", "days_to_final",
    ),
    "INSUFFICIENT_DATA": (
        "assessments_earned", "midterm_max", "coursework_max",
        "pending_assessments_weight", "final_max", "days_to_final",
    ),
    "FINAL_ALREADY_TAKEN": ("earned_before_final", "final_score", "total", "passed"),
}

SECTIONS = ("assessments", "attendance", "trend", "missing")


def compact(value):
    """Drop None values and empty lists or dicts: fewer tokens for the model.

    0 and False are real values, so they stay.
    """
    if isinstance(value, dict):
        cleaned = {key: compact(item) for key, item in value.items()}
        return {k: v for k, v in cleaned.items() if v is not None and v != [] and v != {}}
    if isinstance(value, list):
        return [compact(item) for item in value]
    return value


def position_view(overview):
    view = {"status": overview["status"]}
    for key in POSITION_KEYS.get(overview["status"], ()):
        if overview.get(key) is not None:
            view[key] = overview[key]
    if overview.get("course_total_ok") is False:
        view["course_total"] = overview["course_total"]
        view["course_total_ok"] = False
    return view


def risk_view(risk):
    if risk["status"] != "OK":
        view = {"status": risk["status"]}
        for key in ("total", "passed"):
            if key in risk:
                view[key] = risk[key]
        return view
    return {
        "level": risk["risk_level"],
        "range": risk["risk_range"],
        "escalated_by_time": risk["escalated_by_time"] or None,
        "evidence": risk["evidence"],
        "midterm_scenarios": risk["midterm_scenarios"],
        "data_gaps": risk["data_gaps"],
    }


def attendance_view(attendance):
    if attendance["status"] != "OK":
        return {"status": attendance["status"]}
    keys = ("attendance_pct", "attended", "absent", "recorded", "not_recorded",
            "current_absence_streak", "longest_absence_streak")
    view = {key: attendance[key] for key in keys}
    view["recent_lectures"] = attendance["recent"]["lectures"]
    view["recent_pct"] = attendance["recent"]["attendance_pct"]
    return view


def trend_view(trend):
    if trend["status"] != "OK":
        return {"status": trend["status"], "points": trend.get("points")}
    keys = ("direction", "earlier_avg_pct", "recent_avg_pct",
            "change_pct_points", "biggest_drop")
    return {key: trend[key] for key in keys}


def work_view(missing):
    if missing["status"] != "OK":
        return {"status": missing["status"]}
    return {
        "missing_count": missing["missing_count"],
        "missing_points_lost": missing["missing_points_lost"],
        "missing": [m["name"] for m in missing["missing"]],
        "late": [w["name"] for w in missing["late"]],
        "upcoming": [
            {"name": u["name"], "days_left": u["days_left"]} for u in missing["upcoming"]
        ],
    }


def loss_view(breakdown):
    """The type of work that lost the most marks, with how many marks and what percent."""
    if breakdown["status"] != "OK" or breakdown["biggest_loss_type"] is None:
        return None
    kind = breakdown["biggest_loss_type"]
    group = breakdown["by_type"][kind]
    return {
        "type": kind,
        "points_lost": group["points_lost"],
        "performance_pct": group["performance_pct"],
    }

def make_snapshot(state):
    """The whole picture of one course, as small as we can make it."""
    return compact({
        "course": state["name"],
        "position": position_view(state["overview"]),
        "risk": risk_view(state["risk"]),
        "attendance": attendance_view(state["attendance"]),
        "trend": trend_view(state["trend"]),
        "most_points_lost_in": loss_view(state["breakdown"]),
        "work": work_view(state["missing"]),
    })


def make_details(state, section):
    """The full detail behind one part of the snapshot."""
    if section == "assessments":
        breakdown = state["breakdown"]
        if breakdown["status"] != "OK":
            return {"status": breakdown["status"]}
        keep = ("name", "type", "status", "score", "pct", "weight", "points_lost")
        return compact({
            "assessments": [{key: a[key] for key in keep} for a in breakdown["assessments"]],
            "by_type": breakdown["by_type"],
            "biggest_loss_type": breakdown["biggest_loss_type"],
        })
    if section == "attendance":
        return compact(state["attendance"])
    if section == "trend":
        return compact(state["trend"])
    if section == "missing":
        return compact(state["missing"])
    return {"status": "UNKNOWN_SECTION", "allowed": list(SECTIONS)}


def make_courses_overview(loaded, today):
    """One line per course, the most urgent first. loaded = (user_course_id, completed, data)."""
    if not loaded:
        return {"status": "NO_COURSES"}

    courses = []
    for user_course_id, completed, data in loaded:
        state = build_course_state(data, today)
        risk = state["risk"]
        entry = {
            "user_course_id": user_course_id,
            "course": state["name"],
            "completed": completed or None,
            "days_to_final": state["overview"]["days_to_final"],
        }
        if risk["status"] == "OK":
            entry["risk"] = risk["risk_level"]
            entry["risk_range"] = risk["risk_range"]
            entry["main_reason"] = risk["evidence"][0]["code"] if risk["evidence"] else None
            entry["gaps"] = risk["data_gaps"]
        else:
            entry["risk"] = risk["status"]
        courses.append(entry)

    courses.sort(key=lambda c: (
        RISK_RANK.get(c["risk"], 5),
        c["days_to_final"] if c["days_to_final"] is not None else 10**6,
    ))
    return compact({"status": "OK", "courses": courses})


def plan_items(state):
    """Everything a study plan can be built from, in priority order."""
    items = []
    missing = state["missing"]

    if missing["status"] == "OK":
        for u in missing["upcoming"]:
            items.append({
                "kind": "upcoming_work", "name": u["name"], "type": u["type"],
                "weight": u["weight"], "due_in_days": u["days_left"],
            })
        for m in missing["missing"][:PLAN_MAX_MISSING]:
            items.append({
                "kind": "missing_work", "name": m["name"], "type": m["type"],
                "points_lost": m["points_lost"], "days_overdue": m["days_overdue"],
            })

    attendance = state["attendance"]
    if attendance["status"] == "OK":
        seen = set()
        listed = 0
        for absence in attendance["absences"]:
            topic = absence["topic"]
            if topic is not None:
                if topic in seen:
                    continue
                seen.add(topic)
            items.append({
                "kind": "missed_lecture", "lecture": absence["name"],
                "date": absence["date"], "topic": topic,
            })
            listed += 1
            if listed >= PLAN_MAX_TOPICS:
                break

    breakdown = state["breakdown"]
    if breakdown["status"] == "OK":
        by_type = breakdown["by_type"]
        rated = {
            kind: g["performance_pct"] for kind, g in by_type.items()
            if g["points_lost"] > 0 and g["performance_pct"] is not None
        }
        lowest_pct = min(rated, key=rated.get) if rated else None

        measures = {}
        if breakdown["biggest_loss_type"] is not None:
            measures.setdefault(breakdown["biggest_loss_type"], []).append("most_points_lost")
        if lowest_pct is not None:
            measures.setdefault(lowest_pct, []).append("lowest_percentage")

        for kind, measure in measures.items():
            items.append({
                "kind": "weak_type", "type": kind,
                "points_lost": by_type[kind]["points_lost"],
                "performance_pct": by_type[kind]["performance_pct"],
                "measure": measure,
            })

    return items


def spread(items, weeks):
    """Undated items fill the weeks in priority order. Upcoming work goes to its due week."""
    plan = [[] for _ in range(weeks)]
    undated = [i for i in items if i.get("due_in_days") is None]
    dated = [i for i in items if i.get("due_in_days") is not None]

    if undated:
        per_week = -(-len(undated) // weeks)   # divide and round up
        for index, item in enumerate(undated):
            plan[index // per_week].append(item)

    for item in dated:
        week_index = min(max(0, (item["due_in_days"] - 1) // 7), weeks - 1)
        plan[week_index].append(item)

    return plan


WEAK_REASONS = {
    "most_points_lost": "lost the most marks",
    "lowest_percentage": "has the lowest percentage",
}

TYPE_AR = {"quiz": "كويز", "assignment": "واجب", "oral": "شفوي", "project": "مشروع",
           "practical": "عملي", "section_attendance": "حضور السكشن"}
TYPE_AR_ALL = {"quiz": "الكويزات", "assignment": "الواجبات", "oral": "الشفوي",
               "project": "المشروع", "practical": "العملي", "section_attendance": "حضور السكشن"}
WEAK_REASONS_AR = {"most_points_lost": "أكتر نوع ضاعت منه درجات",
                   "lowest_percentage": "أقل نوع في نسبة الأداء"}


def fmt(value):
    """10.0 becomes 10 and 3.5 stays 3.5: shorter for the model."""
    return f"{value:g}"


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")


def days_ar(count):
    if count == 1:
        return "يوم واحد"
    if count == 2:
        return "يومين"
    if count <= 10:
        return f"{count} أيام"
    return f"{count} يوم"


def marks_ar(value):
    if value == 1:
        return "درجة واحدة"
    if value == 2:
        return "درجتين"
    if float(value).is_integer() and 3 <= value <= 10:
        return f"{fmt(value)} درجات"
    return f"{fmt(value)} درجة"


def describe_item_en(item):
    """One short line for a plan item: what it is, with its reason and numbers. Built by code."""
    kind = item["kind"]

    if kind == "upcoming_work":
        days = item.get("due_in_days")
        if days is None:
            due = "has no due date"
        elif days == 0:
            due = "is due today"
        else:
            due = f"is due in {plural(days, 'day')}"
        return f"{item['name']} ({item['type']}) {due}, worth {fmt(item['weight'])} marks"

    if kind == "missing_work":
        return (
            f"{item['name']} ({item['type']}) was not submitted: "
            f"{fmt(item['points_lost'])} marks lost, {plural(item['days_overdue'], 'day')} overdue"
        )

    if kind == "missed_lecture":
        line = f"Missed {item['lecture']} on {item['date']}"
        return line if item.get("topic") is None else f"{line}: topic {item['topic']}"

    if kind == "weak_type":
        why = " and ".join(WEAK_REASONS[m] for m in item["measure"])
        return (
            f"{item['type']} work {why}: {fmt(item['points_lost'])} marks lost, "
            f"{fmt(item['performance_pct'])}% performance"
        )

    if kind == "review":
        return "Review the items of the earlier weeks"

    return kind


def describe_item_ar(item):
    """The same line in simple Egyptian Arabic. Nouns, not commands: neutral for any student."""
    kind = item["kind"]

    if kind == "upcoming_work":
        label = TYPE_AR.get(item["type"], item["type"])
        days = item.get("due_in_days")
        if days is None:
            due = "مالوش ميعاد محدد"
        elif days == 0:
            due = "ميعاده النهارده"
        else:
            due = f"ميعاده بعد {days_ar(days)}"
        return f"{item['name']} ({label}) {due}، ووزنه {marks_ar(item['weight'])}"

    if kind == "missing_work":
        label = TYPE_AR.get(item["type"], item["type"])
        line = f"{item['name']} ({label}) ما اتسلّمش وضاع فيه {marks_ar(item['points_lost'])}"
        overdue = item["days_overdue"]
        return line if overdue == 0 else f"{line}، ومتأخر {days_ar(overdue)}"

    if kind == "missed_lecture":
        line = f"مراجعة {item['lecture']} (فاتتك بتاريخ {item['date']})"
        return line if item.get("topic") is None else f"{line}، موضوعها: {item['topic']}"

    if kind == "weak_type":
        label = TYPE_AR_ALL.get(item["type"], item["type"])
        why = " و".join(WEAK_REASONS_AR[m] for m in item["measure"])
        return (
            f"{label}: {why}، ضاع {marks_ar(item['points_lost'])} "
            f"ونسبة الأداء {fmt(item['performance_pct'])}%"
        )

    if kind == "review":
        return "مراجعة اللي فات"

    return kind


def describe_item(item, language="en"):
    return describe_item_ar(item) if language == "ar" else describe_item_en(item)


def fmt(value):
    """10.0 becomes 10 and 3.5 stays 3.5: shorter for the model."""
    return f"{value:g}"


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")



def build_plan(state):
    """The plan with raw items, before any wording. Words are added by describe_item."""
    overview = state["overview"]
    days = overview.get("days_to_final")
    if days is None:
        return {"status": "NO_EXAM_DATE"}
    if days < 0:
        return {"status": "EXAM_DATE_PASSED"}

    context = {
        "course": state["name"],
        "days_to_final": days,
        "risk": state["risk"].get("risk_level"),
        "required_in_final": overview.get("required_in_final"),
    }
    items = plan_items(state)
    if not items:
        return {"status": "NO_ITEMS", **context}

    weeks = min(max(1, round(days / 7)), PLAN_MAX_WEEKS)
    plan = spread(items, weeks)
    return {
        "status": "OK",
        **context,
        "weeks": [
            {"week": number, "items": week or [{"kind": "review"}]}
            for number, week in enumerate(plan, start=1)
        ],
    }


def make_study_plan(state, language="en"):
    """The plan as a list of weeks, each item a kind and a short line."""
    plan = build_plan(state)
    if plan["status"] != "OK":
        return compact(plan)
    return compact({
        **plan,
        "weeks": [
            {
                "week": week["week"],
                "items": [
                    {"kind": i["kind"], "line": describe_item(i, language)}
                    for i in week["items"]
                ],
            }
            for week in plan["weeks"]
        ],
    })


def render_plan_text(plan, language="en"):
    """The whole plan as text, one line per week, in the student's language."""
    label = "الأسبوع" if language == "ar" else "Week"
    separator = "؛ " if language == "ar" else "; "
    return "\n".join(
        f"{label} {week['week']}: "
        + separator.join(describe_item(i, language) for i in week["items"])
        for week in plan["weeks"]
    )


def make_study_plan_text(state, language="en"):
    """What the study plan tool returns: the finished plan, ready to be copied."""
    plan = build_plan(state)
    if plan["status"] != "OK":
        return compact(plan)
    return {
        "status": "OK",
        "course": plan["course"],
        "days_to_final": plan["days_to_final"],
        "weeks": len(plan["weeks"]),
        "plan_text": render_plan_text(plan, language),
    }