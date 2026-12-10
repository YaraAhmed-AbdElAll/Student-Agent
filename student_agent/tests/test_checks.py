import json

from student_agent import checks

SNAPSHOT = json.dumps({
    "course": "Data Structures",
    "position": {
        "status": "OK", "earned_so_far": 26.5, "coursework_max": 50.0,
        "required_in_final": 23.5, "required_pct_of_final": 47.0, "final_max": 50.0,
        "final_min": 20, "binding_rule": "TOTAL", "pass_still_possible": True,
        "days_to_final": 22,
    },
    "risk": {"level": "MEDIUM", "evidence": [
        {"code": "TREND_DOWN", "level": "MEDIUM",
         "facts": {"earlier_avg_pct": 60.0, "recent_avg_pct": 40.0}},
        {"code": "LOW_ATTENDANCE", "level": "MEDIUM",
         "facts": {"attendance_pct": 70.0, "absent": 3, "recorded": 10}},
    ]},
})
PASSING = json.dumps({"outcome": "PASS_GUARANTEED", "total_if_pending_zero": 56.5,
                      "pass_mark": 50, "final_min": 20})
PLAN = json.dumps({"status": "OK", "weeks": 2,
                   "plan_text": "Week 1: Missed Lecture 3 on 2026-10-03; Quiz is due in 5 days\nWeek 2: Review"})


def test_numbers_from_the_tool_and_the_question_pass():
    reply = "You have 26.5 so far and need 23.5 in the final (47 %), and 30 is your what-if."
    assert checks.check_numbers(reply, "If I get 30?", [SNAPSHOT]) == []


def test_an_invented_number_is_caught():
    reply = "You have 26.5 out of 100."
    assert checks.check_numbers(reply, "How am I?", [SNAPSHOT]) == [
        "number not in any tool result: 100"]


def test_arabic_digits_are_read():
    assert checks.check_numbers("معاك ٢٦.٥ درجة", "q", [SNAPSHOT]) == []
    assert checks.check_numbers("معاك ١٠٠ درجة", "q", [SNAPSHOT]) == [
        "number not in any tool result: 100"]


def test_week_labels_are_not_checked_as_numbers():
    assert checks.check_numbers("Week 7: review", "q", [SNAPSHOT]) == []
    assert checks.check_numbers("الأسبوع 7: مراجعة", "q", [SNAPSHOT]) == []


def test_weeks_worked_out_from_the_days_are_allowed():
    assert checks.check_numbers("About 3 weeks left.", "q", [SNAPSHOT]) == []
    assert checks.check_numbers("About 9 weeks left.", "q", [SNAPSHOT]) == [
        "number not in any tool result: 9"]


def test_internal_names_are_caught():
    reply = "Your TOTAL rule and required_in_final from the snapshot."
    found = checks.check_internal_names(reply)
    assert "internal name shown: TOTAL" in found
    assert "internal name shown: required_in_final" in found
    assert "internal name shown: snapshot" in found


def test_normal_words_are_not_internal_names():
    assert checks.check_internal_names("Your total is fine and the final is close.") == []


def test_unsupported_sources_are_caught():
    assert checks.check_unsupported_sources("Check the student portal.") != []
    assert checks.check_unsupported_sources("شوف البوابة") != []
    assert checks.check_unsupported_sources("Ask the instructor.") == []


def test_certainty_needs_the_guaranteed_outcome():
    assert checks.check_certainty("You will definitely pass.", [SNAPSHOT]) != []
    assert checks.check_certainty("You will definitely pass.", [PASSING]) == []
    assert checks.check_certainty("You may pass.", [SNAPSHOT]) == []


def test_gendered_arabic_is_caught_only_for_arabic_questions():
    assert checks.check_gender("لو حابب تشوف التفاصيل", "أنا عامل إيه؟") != []
    assert checks.check_gender("لو تحب تشوف التفاصيل", "أنا عامل إيه؟") == []
    assert checks.check_gender("لو حابب", "How am I doing?") == []


def test_the_reply_language_must_match_the_question():
    assert checks.check_language("Hello", "أنا عامل إيه؟") != []
    assert checks.check_language("أهلا", "How am I?") != []
    assert checks.check_language("أهلا", "أنا عامل إيه؟") == []
    assert checks.check_language("Hello", "How am I?") == []


def test_length_limit():
    short = "One. Two. Three."
    long = "One. Two. Three. Four. Five. Six. Seven."
    assert checks.check_length(short) == []
    assert checks.check_length(long) == ["too long: 7 sentences"]
    assert checks.check_length("You have 26.5 marks. Need 23.5.") == []


def test_the_plan_must_be_copied_exactly():
    text = json.loads(PLAN)["plan_text"]
    assert checks.check_plan_copied("Here you go:\n" + text + "\nWant changes?", [PLAN]) == []
    bulleted = "\n".join("- " + line for line in text.split("\n"))
    assert checks.check_plan_copied(bulleted, [PLAN]) == []
    assert checks.check_plan_copied("Week 1: review linked lists", [PLAN]) == [
        "the plan was not copied exactly from the tool"]


def test_results_that_are_not_json_are_ignored():
    assert checks.check_plan_copied("anything", ["not json", "{broken"]) == []


def test_data_gaps_must_be_mentioned():
    gap = json.dumps({"risk": {"data_gaps": ["MIDTERM_NOT_RECORDED"]}})
    assert checks.check_gaps_mentioned("Your midterm mark is not recorded.", [gap]) == []
    assert checks.check_gaps_mentioned("All good.", [gap]) == [
        "the missing midterm was not mentioned"]
    assert checks.check_gaps_mentioned("All good.", [SNAPSHOT]) == []


def test_tool_expectations():
    assert checks.check_tools(["a"], any_of={"a", "b"}, forbidden={"c"}) == []
    assert checks.check_tools(["c"], any_of={"a"}, forbidden={"c"}) == [
        "expected one of ['a'], used ['c']", "must not use c"]
    assert checks.check_tools([], any_of=(), forbidden=()) == []


def test_a_clean_answer_passes_every_check():
    reply = "You have 26.5 so far. You need at least 23.5 in the final. Want the details?"
    assert checks.check_reply("How am I doing?", reply, ["get_course_snapshot"], [SNAPSHOT],
                              any_of={"get_course_snapshot"}) == []


def test_every_problem_is_reported():
    reply = "لو حابب تشوف، الـ TOTAL rule تقول 100 من البوابة."
    failures = checks.check_reply("أنا عامل إيه؟", reply, ["get_course_snapshot"], [SNAPSHOT])
    text = " | ".join(failures)
    assert "gendered" in text
    assert "internal name shown: TOTAL" in text
    assert "100" in text
    assert "بوابة" in text


def test_a_plan_answer_is_not_judged_on_length():
    text = json.loads(PLAN)["plan_text"]
    reply = text + "\n" + "Sentence. " * 8
    failures = checks.check_reply("Make me a plan.", reply, ["get_study_plan_outline"], [PLAN])
    assert not any("too long" in f for f in failures)


def test_capitalised_risk_levels_and_evidence_names_are_internal_names():
    assert checks.check_internal_names("The risk level is HIGH.") == ["internal name shown: HIGH"]
    found = checks.check_internal_names("It is medium: Trend Down and Low Attendance.")
    assert "internal name shown: Trend Down" in found
    assert "internal name shown: Low Attendance" in found
    assert checks.check_internal_names("The risk is high and your attendance is low.") == []


def test_a_garbled_answer_is_caught():
    assert checks.check_garbled("Sorry\n\n...\n\n…\n\n...\n\nok") == ["the answer is garbled"]
    assert checks.check_garbled("You have 26.5 so far.") == []


def test_look_alike_hyphens_do_not_break_the_plan_check():
    plan = json.dumps({"plan_text": "Week 1: Missed Lecture 3 on 2026-10-03"})
    assert checks.check_plan_copied("Week 1: Missed Lecture 3 on 2026\u201110\u201103", [plan]) == []    