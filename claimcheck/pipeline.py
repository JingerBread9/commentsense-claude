"""Glue: comment -> claims -> sources -> documents -> verdicts.

Every intermediate result is kept in the output so the eval can score it
later without re-calling the API.
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

from . import config
from .extract import extract_claims
from .fetch import build_documents
from .judge import judge_claim
from .search import search_sources


class Cancelled(Exception):
    pass


def verify_claim(client, claim: str, usage: dict, use_citations: bool = True, cancel=None):
    found = search_sources(client, claim, usage)
    if cancel is not None and cancel.is_set():
        raise Cancelled  # past the deadline: skip fetching and judging
    docs = build_documents(found["sources"])
    if cancel is not None and cancel.is_set():
        raise Cancelled
    result = judge_claim(client, claim, docs, usage, use_citations=use_citations)
    return {
        "claim": claim,
        **result,
        "queries": found["queries"],
        "sources_seen": [{k: s[k] for k in ("url", "title", "page_age")} for s in found["sources"]],
        "documents": docs,
    }


def _placeholder(claim, verdict, explanation):
    return {
        "claim": claim, "verdict": verdict, "explanation": explanation, "evidence": [],
        "parse_error": False, "skipped": True, "queries": [], "sources_seen": [], "documents": [],
    }


def _merge_usage(total, part):
    for k, v in part.items():
        total[k] = total.get(k, 0) + v


def run(comment: str, use_citations: bool = True, client=None, deadline_s: float | None = None):
    """Check every claim in parallel. With deadline_s, claims not finished in time
    come back as verdict TIMEOUT instead of holding up the whole response."""
    client = client or config.get_client()
    usage, t0 = {}, time.time()
    claims = extract_claims(client, comment, usage)
    results, timed_out = [], 0
    if claims:
        cancel = threading.Event()
        parts = [{} for _ in claims]
        pool = ThreadPoolExecutor(max_workers=len(claims))
        futs = [
            pool.submit(verify_claim, client, c["claim"], parts[i], use_citations, cancel)
            for i, c in enumerate(claims)
        ]
        remaining = None if deadline_s is None else max(0.0, deadline_s - (time.time() - t0))
        done, _ = wait(futs, timeout=remaining)
        cancel.set()
        pool.shutdown(wait=False, cancel_futures=True)
        for c, f, part in zip(claims, futs, parts):
            if f not in done:
                timed_out += 1
                r = _placeholder(c["claim"], "TIMEOUT",
                                 f"Couldn't find evidence within {deadline_s:g} seconds.")
            elif f.exception() is not None:
                e = f.exception()
                r = _placeholder(c["claim"], "ERROR", f"{type(e).__name__}: {e}")
            else:
                r = f.result()
            r["span"] = c.get("span")
            results.append(r)
            _merge_usage(usage, part)  # timed-out claims: usage so far
    return {
        "comment": comment,
        "model": config.MODEL,
        "use_citations": use_citations,
        "claims": results,
        "timed_out": timed_out,
        "deadline_s": deadline_s,
        "usage": usage,
        "seconds": round(time.time() - t0, 1),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def save(output: dict, out_dir: str = "runs") -> Path:
    Path(out_dir).mkdir(exist_ok=True)
    path = Path(out_dir) / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2))
    return path
