"""Build the eval set: a balanced FEVER sample + a frozen Wikipedia corpus.

    python -m eval.build_dataset --per-label 50

Writes
  data/claims.jsonl   id, claim, label (SUPPORTED/REFUTED/NOT_ENOUGH_INFO), gold_titles
  data/corpus.jsonl   one Wikipedia page per line: title, url, paragraphs (lead section)

Corpus = gold evidence pages for every claim + the top Wikipedia search hits
for every claim (including NOT ENOUGH INFO claims). Retrieval then has to find
the right page among all of them, as in FEVER's original setup.

FEVER labels were written against a 2017 Wikipedia dump. We use today's lead
sections, so a few labels may have drifted. We keep only claims whose gold
evidence is a single sentence from a single page, which limits that drift.
"""
import argparse
import json
import random
import time
from pathlib import Path

import httpx

FEVER_URL = "https://fever.ai/download/fever/shared_task_dev.jsonl"
WIKI_API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "commentsense-claude-eval/0.1 (research; github.com/JingerBread9/commentsense-claude)"}
LABELS = {"SUPPORTS": "SUPPORTED", "REFUTES": "REFUTED", "NOT ENOUGH INFO": "NOT_ENOUGH_INFO"}
DATA = Path("data")
CACHE = DATA / "wiki_cache.jsonl"  # requested title -> page (or null), so reruns resume
REQUEST_PAUSE = 0.3


def fever_title(t: str) -> str:
    for a, b in {"-LRB-": "(", "-RRB-": ")", "-COLON-": ":", "-LSB-": "[", "-RSB-": "]", "_": " "}.items():
        t = t.replace(a, b)
    return t


def load_fever(client):
    cache = DATA / "fever_dev.jsonl"
    if not cache.exists():
        print("downloading FEVER dev set...")
        r = client.get(FEVER_URL, timeout=120)
        r.raise_for_status()
        cache.write_bytes(r.content)
    return [json.loads(l) for l in cache.read_text(encoding="utf-8").splitlines()]


def single_page_gold(row):
    """Titles from the first evidence set that is one sentence on one page."""
    for ev_set in row["evidence"]:
        if len(ev_set) == 1 and ev_set[0][2]:
            return [fever_title(ev_set[0][2])]
    return None


class WikiError(RuntimeError):
    pass


def wiki_get(client, params, retries=6):
    """GET the MediaWiki API politely: pause between calls, honor 429 Retry-After."""
    last = ""
    for attempt in range(retries):
        time.sleep(REQUEST_PAUSE)
        try:
            r = client.get(WIKI_API, params={**params, "format": "json", "formatversion": 2, "maxlag": 5},
                           timeout=30)
        except httpx.HTTPError as e:
            last = f"{type(e).__name__}: {e}"
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 200 and "error" not in r.text[:200]:
            return r.json()
        last = f"HTTP {r.status_code}: {r.text[:150]!r}"
        wait = r.headers.get("retry-after")
        time.sleep(min(float(wait), 60) if wait and wait.isdigit() else 2 ** attempt)
    raise WikiError(last)


def search_titles(client, claim, n=3):
    try:
        data = wiki_get(client, {"action": "query", "list": "search", "srsearch": claim, "srlimit": n})
    except WikiError as e:
        print(f"\n  search skipped ({e})")
        return []
    return [h["title"] for h in data["query"]["search"]]


def fetch_intro(client, title):
    data = wiki_get(client, {
        "action": "query", "prop": "extracts|info", "inprop": "url", "titles": title,
        "explaintext": 1, "exintro": 1, "redirects": 1,
    })
    page = data["query"]["pages"][0]
    text = page.get("extract") or ""
    paras = [p.strip() for p in text.split("\n") if len(p.strip()) > 30]
    if page.get("missing") or not paras:
        return None
    return {"title": page["title"], "url": page["fullurl"], "paragraphs": paras, "requested": title}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-label", type=int, default=50)
    ap.add_argument("--search-hits", type=int, default=3)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    client = httpx.Client(headers=UA, follow_redirects=True)

    rows = load_fever(client)
    rng = random.Random(args.seed)
    rng.shuffle(rows)
    picked, counts = [], {v: 0 for v in LABELS.values()}
    pages, resolved = {}, {}  # canonical title -> page; requested title -> canonical

    cache = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            cache[row["requested"]] = row["page"]
    cache_f = open(CACHE, "a", encoding="utf-8")

    def get_page(title):
        if title in resolved:
            return resolved[title]
        if title in cache:
            p = cache[title]
        else:
            try:
                p = fetch_intro(client, title)
            except WikiError as e:
                print(f"\n  page skipped: {title} ({e})")
                return None  # not cached: a rerun will try again
            cache_f.write(json.dumps({"requested": title, "page": p}, ensure_ascii=False) + "\n")
            cache_f.flush()
        resolved[title] = p["title"] if p else None
        if p:
            pages.setdefault(p["title"], p)
        return resolved[title]

    for row in rows:
        label = LABELS[row["label"]]
        if counts[label] >= args.per_label:
            if all(c >= args.per_label for c in counts.values()):
                break
            continue
        gold = []
        if label != "NOT_ENOUGH_INFO":
            titles = single_page_gold(row)
            if not titles:
                continue
            gold = [get_page(t) for t in titles]
            if not all(gold):
                continue  # page renamed/deleted since 2017
        for t in search_titles(client, row["claim"], args.search_hits):
            get_page(t)
        picked.append({"id": row["id"], "claim": row["claim"], "label": label, "gold_titles": gold})
        counts[label] += 1
        print(f"{sum(counts.values()):>4} claims, {len(pages):>4} pages  {counts}", end="\r")

    with open(DATA / "claims.jsonl", "w", encoding="utf-8") as f:
        for c in picked:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(DATA / "corpus.jsonl", "w", encoding="utf-8") as f:
        for p in sorted(pages.values(), key=lambda p: p["title"]):
            f.write(json.dumps({k: p[k] for k in ("title", "url", "paragraphs")}, ensure_ascii=False) + "\n")
    print(f"\nwrote {len(picked)} claims {counts} and {len(pages)} pages to data/")


if __name__ == "__main__":
    main()
