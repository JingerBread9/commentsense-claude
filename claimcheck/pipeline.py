"""Glue: comment -> claims -> sources -> documents -> verdicts.

Every intermediate result is kept in the output so the Day 3 eval can score
it later without re-calling the API.
"""
import json
import time
from datetime import datetime
from pathlib import Path

from . import config
from .extract import extract_claims
from .fetch import build_documents
from .judge import judge_claim
from .search import search_sources


def verify_claim(client, claim: str, usage: dict, use_citations: bool = True):
    found = search_sources(client, claim, usage)
    docs = build_documents(found["sources"])
    result = judge_claim(client, claim, docs, usage, use_citations=use_citations)
    return {
        "claim": claim,
        **result,
        "queries": found["queries"],
        "sources_seen": [{k: s[k] for k in ("url", "title", "page_age")} for s in found["sources"]],
        "documents": docs,
    }


def run(comment: str, use_citations: bool = True, client=None):
    client = client or config.get_client()
    usage, t0 = {}, time.time()
    claims = extract_claims(client, comment, usage)
    results = []
    for c in claims:
        r = verify_claim(client, c["claim"], usage, use_citations=use_citations)
        r["span"] = c.get("span")
        results.append(r)
    return {
        "comment": comment,
        "model": config.MODEL,
        "use_citations": use_citations,
        "claims": results,
        "usage": usage,
        "seconds": round(time.time() - t0, 1),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def save(output: dict, out_dir: str = "runs") -> Path:
    Path(out_dir).mkdir(exist_ok=True)
    path = Path(out_dir) / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2))
    return path
