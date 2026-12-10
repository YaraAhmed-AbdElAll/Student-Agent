import os

from dotenv import load_dotenv

from student_agent.config import MAX_REPLY_TOKENS

load_dotenv()

PROVIDERS = ("groq", "gemini")


def _require(*names):
    """Read settings from the environment and name the ones that are missing."""
    values = {name: os.getenv(name) for name in names}
    missing = [name for name, value in values.items() if value is None]
    if missing:
        raise RuntimeError(f"Missing in .env: {', '.join(missing)}")
    return values


def _temperature():
    value = os.getenv("LLM_TEMPERATURE", "0")
    try:
        return float(value)
    except ValueError:
        raise RuntimeError(f"LLM_TEMPERATURE must be a number, not {value!r}")


def _groq():
    from langchain_groq import ChatGroq

    env = _require("GROQ_API_KEY", "GROQ_MODEL")
    extra = {}
    effort = os.getenv("GROQ_REASONING_EFFORT")
    if effort:
        extra["model_kwargs"] = {"reasoning_effort": effort}
    return ChatGroq(
        model=env["GROQ_MODEL"], temperature=_temperature(), max_retries=2,
        max_tokens=MAX_REPLY_TOKENS, **extra,
    )


def _gemini():
    from langchain_google_genai import ChatGoogleGenerativeAI

    env = _require("GOOGLE_API_KEY", "GEMINI_MODEL")
    return ChatGoogleGenerativeAI(
        model=env["GEMINI_MODEL"], google_api_key=env["GOOGLE_API_KEY"],
        temperature=_temperature(), max_retries=2, max_output_tokens=MAX_REPLY_TOKENS,
    )


def get_llm():
    """Create the chat model. LLM_PROVIDER in the .env file picks which one."""
    provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    if provider == "groq":
        return _groq()
    if provider == "gemini":
        return _gemini()
    raise RuntimeError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}, not {provider!r}")


def message_text(message):
    """Return the plain text of a model reply.

    Depending on the model and version, the content is either a string
    or a list of blocks. This handles both.
    """
    content = message.content

    if isinstance(content, str):
        return content

    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)