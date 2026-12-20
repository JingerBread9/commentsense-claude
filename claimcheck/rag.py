"""Closed-corpus retrieval: BM25 over Wikipedia lead-section paragraphs.

The corpus is a frozen JSONL file (one page per line), so every eval run sees
exactly the same documents. Output uses the same document format as the web
path (`{url, title, kind, chunks}`), so `judge.py` works unchanged.
"""
import json
import re
from pathlib import Path

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the of in on at to for from by with and or but is are was were be been being "
    "it its this that these those as he she they his her their has have had do does did "
    "not no than then so such who whom which what when where why how".split()
)


def tokenize(text: str):
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP]


class Corpus:
    def __init__(self, path):
        from rank_bm25 import BM25Okapi

        self.passages = []  # (title, url, paragraph)
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            page = json.loads(line)
            for para in page["paragraphs"]:
                self.passages.append((page["title"], page["url"], para))
        # Title is indexed with each paragraph: lead paragraphs often say "He" not the name.
        self.bm25 = BM25Okapi([tokenize(f"{t} {t} {p}") for t, _, p in self.passages])

    def retrieve(self, claim: str, k: int = 8, max_pages: int = 4):
        scores = self.bm25.get_scores(tokenize(claim))
        top = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        docs = {}
        for i in top:
            title, url, para = self.passages[i]
            if title not in docs:
                if len(docs) >= max_pages:
                    continue
                docs[title] = {"url": url, "title": title, "kind": "wiki", "chunks": []}
            docs[title]["chunks"].append(para)
        return list(docs.values())
