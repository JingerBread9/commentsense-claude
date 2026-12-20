"""Run the verifier on the eval set.

    python -m eval.run_eval                       # rag_cite + rag_nocite on all claims
    python -m eval.run_eval --modes web_cite --limit 60

Modes
  rag_cite    BM25 over the frozen Wikipedia corpus -> judge with API citations
  rag_nocite  same retrieved documents -> judge quotes evidence itself (ablation)
  web_cite    live Claude web search -> fetch pages -> judge with citations

The two RAG modes share one retrieval per claim, so the only difference
between them is the citations feature. Results are appended to
results/preds_<mode>.jsonl and the run resumes where it stopped.
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from claimcheck import config
from claimcheck.judge import judge_claim

DATA, RESULTS = Path("data"), Path("results")


def load_jsonl(path):
    p = Path(path)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def append_jsonl(path, row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def retrieval_for(claims, k):
    """Retrieve once per claim and cache to results/retrieval.jsonl."""
    path = RESULTS / "retrieval.jsonl"
    cached = {r["id"]: r for r in load_jsonl(path)}
    missing = [c for c in claims if c["id"] not in cached]
    if missing:
        from claimcheck.rag import Corpus

        corpus = Corpus(DATA / "corpus.jsonl")
        for c in missing:
            docs = corpus.retrieve(c["claim"], k=k)
            row = {"id": c["id"], "docs": docs}
            append_jsonl(path, row)
            cached[c["id"]] = row
    return cached


def run_one(client, mode, claim, docs):
    usage, t0 = {}, time.time()
    if mode == "web_cite":
        from claimcheck.pipeline import verify_claim

        r = verify_claim(client, claim["claim"], usage, use_citations=True)
        docs = r.pop("documents")
    else:
        r = judge_claim(client, claim["claim"], docs, usage, use_citations=(mode == "rag_cite"))
    return {
        "id": claim["id"], "mode": mode, "model": config.MODEL, "claim": claim["claim"],
        "gold": claim["label"], "verdict": r["verdict"], "explanation": r["explanation"],
        "evidence": r["evidence"], "parse_error": r["parse_error"],
        "docs": docs if mode == "web_cite" else None,  # RAG docs live in retrieval.jsonl
        "usage": usage, "seconds": round(time.time() - t0, 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", default=["rag_cite", "rag_nocite"])
    ap.add_argument("--limit", type=int, help="only the first N claims (balanced order)")
    ap.add_argument("--k", type=int, default=8, help="paragraphs retrieved per claim")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    RESULTS.mkdir(exist_ok=True)

    claims = load_jsonl(DATA / "claims.jsonl")
    if args.limit:  # interleave labels so a prefix stays balanced
        by = {}
        for c in claims:
            by.setdefault(c["label"], []).append(c)
        claims = [c for trio in zip(*by.values()) for c in trio][: args.limit]
    retrieval = retrieval_for(claims, args.k) if any(m.startswith("rag") for m in args.modes) else {}
    client = config.get_client()

    for mode in args.modes:
        out = RESULTS / f"preds_{mode}.jsonl"
        done = {r["id"] for r in load_jsonl(out)}
        todo = [c for c in claims if c["id"] not in done]
        print(f"{mode}: {len(done)} done, {len(todo)} to run")
        with ThreadPoolExecutor(args.workers) as pool:
            futs = {
                pool.submit(run_one, client, mode, c, retrieval.get(c["id"], {}).get("docs")): c
                for c in todo
            }
            for i, f in enumerate(as_completed(futs), 1):
                try:
                    append_jsonl(out, f.result())
                except Exception as e:  # keep going; rerun picks it up
                    print(f"\n  {futs[f]['id']}: {type(e).__name__}: {e}")
                print(f"  {i}/{len(todo)}", end="\r")
        print()


if __name__ == "__main__":
    main()
