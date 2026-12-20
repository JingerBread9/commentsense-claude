"""LLM judge for citation faithfulness.

For every SUPPORTED/REFUTED prediction, each distinct cited passage is shown to
a judge model with the claim and the verdict. The judge answers, using only
that passage:
  SUPPORTS_VERDICT  the passage on its own justifies the verdict
  PARTIAL           related and consistent, but not enough on its own
  IRRELEVANT        does not bear on the verdict (or contradicts it)

The judge is a different model from the verifier by default
(CLAIMCHECK_JUDGE_MODEL, default claude-opus-5-5) to reduce self-preference.

    python -m eval.judge_citations
"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from claimcheck import config
from eval.run_eval import RESULTS, append_jsonl, load_jsonl

JUDGE_MODEL = os.getenv("CLAIMCHECK_JUDGE_MODEL", "claude-opus-5-5")
JUDGE_LABELS = ["SUPPORTS_VERDICT", "PARTIAL", "IRRELEVANT"]

PROMPT = """You are auditing a fact-checking system's citation.

Claim: {claim}
System verdict: {verdict}
Cited passage: "{passage}"

Judge ONLY from the cited passage (no outside knowledge):
- SUPPORTS_VERDICT: the passage by itself is enough to conclude the claim is {verdict_word}.
- PARTIAL: the passage is relevant and consistent with the verdict, but not enough on its own.
- IRRELEVANT: the passage does not bear on the verdict, or points the other way.

Give the reason in one short sentence."""

SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": JUDGE_LABELS},
        "reason": {"type": "string"},
    },
    "required": ["label", "reason"],
    "additionalProperties": False,
}


def citations_to_judge(pred):
    seen = []
    for e in pred["evidence"]:
        t = (e.get("cited_text") or "").strip()
        if t and t not in seen:
            seen.append(t)
    return seen


def judge(client, pred, idx, passage):
    word = "true" if pred["verdict"] == "SUPPORTED" else "false"
    r = client.messages.create(
        model=JUDGE_MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": PROMPT.format(
            claim=pred["claim"], verdict=pred["verdict"], passage=passage, verdict_word=word)}],
        extra_body={"output_config": {"format": {"type": "json_schema", "schema": SCHEMA}}},
    )
    text = "".join(b.text for b in r.content if getattr(b, "type", None) == "text")
    if r.stop_reason != "end_turn":
        raise RuntimeError(f"stop_reason={r.stop_reason} for id {pred['id']} idx {idx}")
    out = json.loads(text)
    label = out["label"].upper()
    return {
        "id": pred["id"], "mode": pred["mode"], "idx": idx, "claim": pred["claim"],
        "verdict": pred["verdict"], "cited_text": passage,
        "label": label if label in JUDGE_LABELS else "IRRELEVANT", "reason": out["reason"],
        "judge_model": JUDGE_MODEL,
        "usage": {"input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", default=["rag_cite", "rag_nocite", "web_cite"])
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    client = config.get_client()
    for mode in args.modes:
        preds = load_jsonl(RESULTS / f"preds_{mode}.jsonl")
        if not preds:
            continue
        out = RESULTS / f"citejudge_{mode}.jsonl"
        done = {(r["id"], r["idx"]) for r in load_jsonl(out)}
        jobs = [
            (p, i, t)
            for p in preds if p["verdict"] in ("SUPPORTED", "REFUTED")
            for i, t in enumerate(citations_to_judge(p))
            if (p["id"], i) not in done
        ]
        print(f"{mode}: {len(done)} judged, {len(jobs)} to judge")
        with ThreadPoolExecutor(args.workers) as pool:
            futs = [pool.submit(judge, client, *j) for j in jobs]
            for n, f in enumerate(as_completed(futs), 1):
                try:
                    append_jsonl(out, f.result())
                except Exception as e:
                    print(f"\n  {type(e).__name__}: {e}")
                print(f"  {n}/{len(jobs)}", end="\r")
        print()


if __name__ == "__main__":
    main()
