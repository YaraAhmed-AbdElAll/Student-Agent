import pytest
from langchain_core.messages import AIMessage

from student_agent import llm as llm_module


def use_fake_providers(monkeypatch):
    monkeypatch.setattr(llm_module, "_groq", lambda: "GROQ")
    monkeypatch.setattr(llm_module, "_gemini", lambda: "GEMINI")


def test_provider_defaults_to_groq(monkeypatch):
    use_fake_providers(monkeypatch)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert llm_module.get_llm() == "GROQ"


def test_provider_can_be_switched_from_the_env_file(monkeypatch):
    use_fake_providers(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", " Gemini ")
    assert llm_module.get_llm() == "GEMINI"


def test_unknown_provider_is_refused(monkeypatch):
    use_fake_providers(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "other")
    with pytest.raises(RuntimeError) as error:
        llm_module.get_llm()
    assert "LLM_PROVIDER" in str(error.value)


def test_missing_settings_are_named(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_MODEL", "some-model")
    with pytest.raises(RuntimeError) as error:
        llm_module._require("GROQ_API_KEY", "GROQ_MODEL")
    assert "GROQ_API_KEY" in str(error.value)
    assert "GROQ_MODEL" not in str(error.value)


def test_message_text_of_a_plain_string():
    assert llm_module.message_text(AIMessage(content="hello")) == "hello"


def test_message_text_of_content_blocks():
    blocks = ["Hi ", {"type": "text", "text": "there"}, {"type": "tool_use", "name": "x"}]
    assert llm_module.message_text(AIMessage(content=blocks)) == "Hi there"


def test_message_text_of_an_empty_reply():
    assert llm_module.message_text(AIMessage(content="")) == ""

def test_temperature_setting(monkeypatch):
    monkeypatch.delenv("LLM_TEMPERATURE", raising=False)
    assert llm_module._temperature() == 0.0
    monkeypatch.setenv("LLM_TEMPERATURE", "0.3")
    assert llm_module._temperature() == 0.3
    monkeypatch.setenv("LLM_TEMPERATURE", "warm")
    with pytest.raises(RuntimeError):
        llm_module._temperature()    