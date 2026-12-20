"""Offline tests with a fake client that returns API-shaped objects."""
from types import SimpleNamespace as NS

from claimcheck import fetch, pipeline
from claimcheck.judge import parse_judgment


def usage():
    return NS(input_tokens=10, output_tokens=5, server_tool_use=NS(web_search_requests=1))


class FakeMessages:
    def create(self, **kw):
        tools = kw.get("tools") or []
        if "output_config" in (kw.get("extra_body") or {}):
            assert "tool_choice" not in kw
            return NS(
                stop_reason="end_turn",
                usage=usage(),
                content=[NS(type="text", text='{"claims": [{"claim": "Mount Everest grows about 4 mm per year.", "span": "Everest grows 4mm"}]}')],
            )
        if any(t.get("name") == "web_search" for t in tools):
            return NS(
                stop_reason="end_turn",
                usage=usage(),
                content=[
                    NS(type="server_tool_use", input={"query": "Everest growth per year"}),
                    NS(type="web_search_tool_result", content=[
                        NS(url="https://a.example/everest", title="Everest", page_age=None),
                        NS(url="https://b.example/other", title="Other", page_age=None)]),
                    NS(type="text", text="Sources say it rises a few mm.", citations=[
                        NS(type="web_search_result_location", url="https://b.example/other",
                           cited_text="Everest rises roughly 4 mm a year.")]),
                ],
            )
        # judge call: check document blocks are built correctly
        doc = kw["messages"][0]["content"][0]
        assert doc["type"] == "document" and doc["citations"]["enabled"]
        assert doc["source"]["type"] == "content"
        return NS(
            stop_reason="end_turn",
            usage=usage(),
            content=[
                NS(type="text", text="Measurements show ", citations=None),
                NS(type="text", text="Everest rises about 4 mm a year.", citations=[
                    NS(type="content_block_location", document_index=0, cited_text="Everest rises roughly 4 mm a year.",
                       start_block_index=0, end_block_index=1)]),
                NS(type="text", text="\n\nVERDICT: SUPPORTED", citations=None),
            ],
        )


def test_end_to_end(monkeypatch):
    # page a fails to fetch -> falls back to its search snippet? it has none, so skipped;
    # page b fails too but has a snippet -> used as a 'snippet' document.
    monkeypatch.setattr(fetch, "fetch_text", lambda url: None)
    out = pipeline.run("Everest grows 4mm a year", client=NS(messages=FakeMessages()))
    c = out["claims"][0]
    assert c["verdict"] == "SUPPORTED" and not c["parse_error"]
    assert c["documents"][0]["kind"] == "snippet"
    assert c["evidence"][0]["url"] == "https://b.example/other"
    assert c["queries"] == ["Everest growth per year"]
    assert out["usage"] == {"input_tokens": 30, "output_tokens": 15, "web_search_requests": 3}


def test_no_citation_mode_parses_quotes():
    docs = [{"url": "u0", "chunks": ["x"]}, {"url": "u1", "chunks": ["y"]}]
    resp = NS(content=[NS(type="text", citations=None, text=(
        'It is false.\n> "The wall is not visible from orbit." [doc 1]\nVERDICT: **REFUTED**'))])
    r = parse_judgment(resp, docs, use_citations=False)
    assert r["verdict"] == "REFUTED"
    assert r["evidence"][0]["url"] == "u1"


def test_missing_verdict_defaults_to_nei():
    r = parse_judgment(NS(content=[NS(type="text", text="unclear", citations=None)]), [], True)
    assert r["verdict"] == "NOT_ENOUGH_INFO" and r["parse_error"]


def test_chunking_drops_short_lines_and_caps():
    text = "menu\n" + "\n".join(["A long paragraph about the topic at hand. " * 3] * 10)
    chunks = fetch.chunk_paragraphs(text, max_chars=400)
    assert all(len(c) >= 40 for c in chunks) and sum(map(len, chunks)) <= 400


def test_deadline_marks_slow_claims_timeout(monkeypatch):
    import threading
    import time as _t

    from claimcheck import pipeline as pl

    monkeypatch.setattr(pl, "extract_claims", lambda client, comment, usage: [
        {"claim": "fast", "span": "a"}, {"claim": "slow", "span": "b"}])
    release = threading.Event()

    def fake_verify(client, claim, usage, use_citations=True, cancel=None):
        usage["input_tokens"] = 10
        if claim == "slow":
            release.wait(2)
        return {"claim": claim, "verdict": "SUPPORTED", "explanation": "", "evidence": [], "parse_error": False}

    monkeypatch.setattr(pl, "verify_claim", fake_verify)
    t0 = _t.time()
    out = pl.run("x", client=object(), deadline_s=0.3)
    release.set()
    assert _t.time() - t0 < 1.0
    assert [c["verdict"] for c in out["claims"]] == ["SUPPORTED", "TIMEOUT"]
    assert out["timed_out"] == 1 and out["claims"][1]["span"] == "b"


def test_build_documents_keeps_rank_order():
    srcs = [{"url": f"u{i}", "title": f"t{i}", "snippets": []} for i in range(5)]
    text = "A paragraph that is long enough to be kept by the chunker for sure."
    docs = fetch.build_documents(srcs, max_sources=2, fetcher=lambda u: None if u == "u0" else text)
    assert [d["url"] for d in docs] == ["u1", "u2"]
