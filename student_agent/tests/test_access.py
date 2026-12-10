from student_agent.access import get_language


def test_language_defaults_to_english():
    assert get_language(None) == "en"
    assert get_language({}) == "en"
    assert get_language({"configurable": {}}) == "en"
    assert get_language({"configurable": {"language": "fr"}}) == "en"


def test_language_is_read_from_the_config():
    assert get_language({"configurable": {"language": "ar"}}) == "ar"
    assert get_language({"configurable": {"language": "en"}}) == "en"