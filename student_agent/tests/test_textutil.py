from student_agent.textutil import fill_plan, has_arabic, looks_garbled, strip_placeholder


def test_looks_garbled():
    assert looks_garbled("Sorry, my response got garbled. With 30 you pass.") is True
    assert looks_garbled("We need to answer: If I get 30, will I pass?") is True
    assert looks_garbled("It looks like there was a formatting issue. Let's keep it simple.") is True
    assert looks_garbled("You\n\n...\n\n…\n\n...\n\nok") is True
    assert looks_garbled("You have 26.5 so far. Need 23.5 in the final.") is False
    assert looks_garbled("Sorry, I can't find that course among yours.") is False
    assert looks_garbled("الأسبوع 1: مراجعة Lecture 3؛ مراجعة Lecture 7") is False
    assert looks_garbled("") is False


def test_fill_and_strip_plan():
    assert fill_plan("Plan:\n[[PLAN]]\nOk?", "Week 1: X") == "Plan:\nWeek 1: X\nOk?"
    assert fill_plan("Here you go.", "Week 1: X") == "Here you go.\n\nWeek 1: X"
    assert strip_placeholder("Sure.\n[[PLAN]]\nBye") == "Sure.\n\nBye"


def test_has_arabic():
    assert has_arabic("أنا عامل إيه؟") is True
    assert has_arabic("How am I doing?") is False