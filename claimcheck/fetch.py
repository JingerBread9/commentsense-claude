"""Turn source URLs into citable documents.

Each document is a list of paragraph chunks. We send them to Claude as
`custom content` documents, so every citation points to a paragraph index.
That makes the citation-faithfulness eval simple: we know exactly which
paragraph was cited.
"""
import httpx

from . import config

UA = "Mozilla/5.0 (claimcheck research tool; +https://github.com/)"


def fetch_text(url: str, timeout: float = 8.0) -> str | None:
    try:
        import trafilatura

        r = httpx.get(url, headers={"User-Agent": UA}, timeout=timeout, follow_redirects=True)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return None
        return trafilatura.extract(r.text, include_comments=False, include_tables=False)
    except Exception:
        return None


def chunk_paragraphs(text: str, max_chars: int = config.MAX_DOC_CHARS, min_len: int = 40):
    chunks, total = [], 0
    for para in (p.strip() for p in text.split("\n")):
        if len(para) < min_len:
            continue
        if total + len(para) > max_chars:
            break
        chunks.append(para)
        total += len(para)
    return chunks


def build_documents(sources, max_sources: int = config.MAX_SOURCES, fetcher=None):
    """Return a list of {url, title, kind, chunks}. kind = 'page' or 'snippet'.

    Candidate pages are fetched in parallel, then kept in ranked order."""
    from concurrent.futures import ThreadPoolExecutor

    fetcher = fetcher or fetch_text
    candidates = sources[: max_sources * 2]
    with ThreadPoolExecutor(max_workers=max(1, len(candidates))) as pool:
        texts = list(pool.map(lambda s: fetcher(s["url"]), candidates))
    docs = []
    for s, text in zip(candidates, texts):
        if len(docs) >= max_sources:
            break
        chunks = chunk_paragraphs(text) if text else []
        kind = "page"
        if not chunks and s.get("snippets"):
            chunks, kind = list(dict.fromkeys(s["snippets"])), "snippet"
        if chunks:
            docs.append({"url": s["url"], "title": s["title"], "kind": kind, "chunks": chunks})
    return docs
