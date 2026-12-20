"""Offline test of the eval pipeline: retrieval -> judge -> citation judge -> score."""
import json
from types import SimpleNamespace as NS

import pytest

from eval import judge_citations, run_eval, score

CORPUS = [
    {"title": "Great Wall of China", "url": "https://en.wikipedia.org/wiki/Great_Wall_of_China",
     "paragraphs": ["The Great Wall of China is a series of fortifications built across northern China.",
                    "Contrary to popular belief, the Great Wall is not visible to the naked eye from low Earth orbit."]},
    {"title": "Mount Everest", "url": "https://en.wikipedia.org/wiki/Mount_Everest",
     "paragraphs": ["Mount Everest is Earth's highest mountain above sea level, located in the Himalayas."]},
    {"title": "Banana", "url": "https://en.wikipedia.org/wiki/Banana",
     "paragraphs": ["Botanically, a banana is a berry produced by several kinds of large herbaceous plants."]},
]
CLAIMS = [
    {"id": 1, "claim": "The Great Wall of China is visible from orbit with the naked eye.", "label": "REFUTED",
     "gold_titles": ["Great Wall of China"]},
    {"id": 2, "claim": "Mount Everest is the highest mountain above sea level.", "label": "SUPPORTED",
     "gold_titles": ["Mount Everest"]},
    {"id": 3, "claim": "Bananas were first grown on Mars.", "label": "NOT_ENOUGH_INFO", "gold_titles": []},
]


class FakeMessages:
    def create(self, **kw):
        u = NS(input_tokens=1000, output_tokens=100, server_tool_use=None)
        content = kw["messages"][0]["content"]
        if isinstance(content, str):  # citation judge (structured output)
            return NS(usage=u, stop_reason="end_turn", content=[NS(type="text", text=json.dumps(
                {"label": "supports_verdict", "reason": "ok"}))])
        docs = [b for b in content if b["type"] == "document"]
        prompt = content[-1]["text"]
        cite = docs[0]["citations"]["enabled"]
        if "Great Wall" in prompt:
            if cite:
                return NS(usage=u, content=[NS(type="text", text="It is not visible.", citations=[NS(
                    type="content_block_location", document_index=0, start_block_index=1, end_block_index=2,
                    cited_text="Contrary to popular belief, the Great Wall is not visible to the naked eye from low Earth orbit.")]),
                    NS(type="text", text="\nVERDICT: REFUTED", citations=None)])
            return NS(usage=u, content=[NS(type="text", citations=None, text=(
                'Not visible.\n> "the Great Wall is visible from space" [doc 0]\nVERDICT: REFUTED'))])
        if "Everest" in prompt:
            return NS(usage=u, content=[NS(type="text", text="Yes.\nVERDICT: SUPPORTED", citations=None)])
        return NS(usage=u, content=[NS(type="text", text="Nothing relevant.\nVERDICT: NOT_ENOUGH_INFO", citations=None)])


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data/corpus.jsonl").write_text("\n".join(json.dumps(p) for p in CORPUS))
    (tmp_path / "data/claims.jsonl").write_text("\n".join(json.dumps(c) for c in CLAIMS))
    fake = NS(messages=FakeMessages())
    monkeypatch.setattr("claimcheck.config.get_client", lambda: fake)
    monkeypatch.setattr("sys.argv", ["x", "--workers", "1"])
    return tmp_path


def test_full_eval(workdir, capsys):
    run_eval.main()
    run_eval.main()  # resume: nothing new
    judge_citations.main()
    score.main()
    s = json.loads((workdir / "results/summary.json").read_text())
    assert s["retrieval_recall"] == 100.0
    m = {r["mode"]: r for r in s["modes"]}
    assert m["rag_cite"]["n"] == 3 and m["rag_cite"]["accuracy"] == 100.0
    assert m["rag_cite"]["quote_match"] == 100.0       # API citations are verbatim
    assert m["rag_nocite"]["quote_match"] == 0.0       # model paraphrased its "quote"
    assert m["rag_cite"]["nei_recall"] == 100.0 and m["rag_cite"]["overclaim_rate"] == 0.0
    assert m["rag_cite"]["uncited_verdicts"] == 50.0   # Everest verdict had no citation
    assert m["rag_cite"]["faithful_verdicts"] == 100.0  # judge saw only the Great Wall one
    assert m["rag_cite"]["cost_per_claim_usd"] == 0.003
    assert "| rag_cite | 3 |" in (workdir / "results/summary.md").read_text()


def test_quote_normalization():
    docs = [{"chunks": ["He said \u201cHello  world.\u201d today"]}]
    assert score.quote_found('"hello world."', docs)
    assert not score.quote_found("goodbye", docs)


def test_kappa():
    assert score.kappa(list("aabb"), list("aabb")) == 1.0
    assert score.kappa(list("abab"), list("aabb")) == 0.0
