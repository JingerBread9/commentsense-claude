"""Shared settings. Override with environment variables."""
import os

try:  # load ANTHROPIC_API_KEY etc. from a local .env file if present
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

MODEL = os.getenv("CLAIMCHECK_MODEL", "claude-sonnet-5-5")
MAX_CLAIMS = int(os.getenv("CLAIMCHECK_MAX_CLAIMS", "5"))
MAX_SEARCHES = int(os.getenv("CLAIMCHECK_MAX_SEARCHES", "3"))
MAX_SOURCES = int(os.getenv("CLAIMCHECK_MAX_SOURCES", "4"))
MAX_DOC_CHARS = int(os.getenv("CLAIMCHECK_MAX_DOC_CHARS", "12000"))

LABELS = ("SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO")


def get_client():
    import anthropic

    return anthropic.Anthropic(max_retries=5)


def add_usage(total: dict, response) -> None:
    """Accumulate token and web search counts so each run reports its cost."""
    u = getattr(response, "usage", None)
    if u is None:
        return
    total["input_tokens"] = total.get("input_tokens", 0) + (u.input_tokens or 0)
    total["output_tokens"] = total.get("output_tokens", 0) + (u.output_tokens or 0)
    stu = getattr(u, "server_tool_use", None)
    if stu is not None:
        total["web_search_requests"] = total.get("web_search_requests", 0) + (
            getattr(stu, "web_search_requests", 0) or 0
        )
