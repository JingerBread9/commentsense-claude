"""Step 2: find candidate sources for one claim with the server-side web search tool.

We keep three things for later eval:
- the queries Claude ran,
- every result URL/title it saw,
- the short `cited_text` snippets from its search answer (fallback evidence
  when a page can't be fetched).
"""
from . import config

PROMPT = """Find sources that could confirm or contradict this claim:

<claim>{claim}</claim>

Search for evidence on BOTH sides, not just support. Prefer primary sources
(official data, papers, original reporting) and established fact-checkers.
Then summarize in 2-3 sentences what the sources say. Do not give a verdict."""

TOOL = {"type": "web_search_20250305", "name": "web_search"}


def search_sources(client, claim: str, usage: dict, max_searches: int = config.MAX_SEARCHES):
    messages = [{"role": "user", "content": PROMPT.format(claim=claim)}]
    tool = {**TOOL, "max_uses": max_searches}
    content = []
    # Server tools can return stop_reason="pause_turn" on long turns; resume a few times.
    for _ in range(3):
        response = client.messages.create(
            model=config.MODEL, max_tokens=2048, tools=[tool], messages=messages
        )
        config.add_usage(usage, response)
        content.extend(response.content)
        if response.stop_reason != "pause_turn":
            break
        messages = messages + [{"role": "assistant", "content": response.content}]
    return parse_search(content)


def parse_search(content):
    queries, sources, snippets = [], {}, {}
    for block in content:
        btype = getattr(block, "type", None)
        if btype == "server_tool_use":
            queries.append(block.input.get("query", ""))
        elif btype == "web_search_tool_result":
            results = block.content
            if not isinstance(results, list):  # error object
                continue
            for r in results:
                if r.url not in sources:
                    sources[r.url] = {
                        "url": r.url,
                        "title": r.title,
                        "page_age": getattr(r, "page_age", None),
                    }
        elif btype == "text":
            for c in getattr(block, "citations", None) or []:
                if getattr(c, "type", None) == "web_search_result_location":
                    snippets.setdefault(c.url, []).append(c.cited_text)
    # Rank: cited URLs first (Claude found them useful), then the rest in result order.
    ordered = sorted(sources.values(), key=lambda s: s["url"] not in snippets)
    for s in ordered:
        s["snippets"] = snippets.get(s["url"], [])
    return {"queries": queries, "sources": ordered}
