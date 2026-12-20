"""Score all modes and write results/summary.md + results/summary.json.

    python -m eval.score

Metrics
  accuracy / macro-F1      verdict vs FEVER gold label
  NEI recall               gold NOT_ENOUGH_INFO -> system also says NOT_ENOUGH_INFO
  over-claim rate          gold NOT_ENOUGH_INFO -> system says SUPPORTED or REFUTED
  uncited verdicts         SUPPORTED/REFUTED with zero citations
  quote match              cited text found verbatim (normalized) in the documents given
  faithful verdicts        SUPPORTED/REFUTED with >=1 citation the judge rates SUPPORTS_VERDICT
  citation precision       share of distinct citations rated SUPPORTS_VERDICT
  retrieval recall@k       gold page among retrieved pages (RAG, SUPPORTED/REFUTED only)

Human check: on first run this writes results/human_check.csv with 20 judged
citations (judge label hidden). Fill the `human_label` column, rerun, and the
summary adds judge-human agreement and Cohen's kappa.
"""
import csv
import json
import random
import re
from collections import Counter
from pathlib import Path

from eval.run_eval import DATA, RESULTS, load_jsonl

LABELS = ["SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO"]
MODES = ["rag_cite", "rag_nocite", "web_cite"]
# USD per million tokens (input, output); web search $10 per 1,000.
PRICES = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
WEB_SEARCH_PRICE = 0.01


def norm(s):
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'")
    return re.sub(r"\s+", " ", s).strip().strip('"').strip().lower()


def quote_found(quote, docs):
    q = norm(quote).rstrip(".")
    return bool(q) and any(q in norm(chunk) for d in docs or [] for chunk in d["chunks"])


def cost(usage, model):
    pin, pout = PRICES.get(model, (0, 0))
    return (usage.get("input_tokens", 0) * pin + usage.get("output_tokens", 0) * pout) / 1e6 + \
        usage.get("web_search_requests", 0) * WEB_SEARCH_PRICE


def pct(n, d):
    return None if not d else round(100 * n / d, 1)


def macro_f1(pairs):
    f1s = []
    for l in LABELS:
        tp = sum(g == l and p == l for g, p in pairs)
        fp = sum(g != l and p == l for g, p in pairs)
        fn = sum(g == l and p != l for g, p in pairs)
        prec = tp / (tp + fp) if tp + fp else 0
        rec = tp / (tp + fn) if tp + fn else 0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0)
    return round(100 * sum(f1s) / len(f1s), 1)


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    return round((po - pe) / (1 - pe), 2) if pe < 1 else 1.0


def score_mode(mode, claims, retrieval):
    preds = load_jsonl(RESULTS / f"preds_{mode}.jsonl")
    if not preds:
        return None
    judged = load_jsonl(RESULTS / f"citejudge_{mode}.jsonl")
    jl = {}
    for j in judged:
        jl.setdefault(j["id"], []).append(j["label"])
    pairs = [(p["gold"], p["verdict"]) for p in preds]
    nei_gold = [p for p in preds if p["gold"] == "NOT_ENOUGH_INFO"]
    decisive = [p for p in preds if p["verdict"] in ("SUPPORTED", "REFUTED")]
    quotes = [
        (e["cited_text"], p["docs"] if p["docs"] is not None else retrieval.get(p["id"], {}).get("docs"))
        for p in preds for e in p["evidence"]
    ]
    judged_decisive = [p for p in decisive if p["id"] in jl]
    model = preds[0]["model"]
    total_cost = sum(cost(p["usage"], model) for p in preds)
    confusion = {g: {l: sum(1 for gg, pp in pairs if gg == g and pp == l) for l in LABELS} for g in LABELS}
    return {
        "mode": mode,
        "n": len(preds),
        "model": model,
        "accuracy": pct(sum(g == p for g, p in pairs), len(pairs)),
        "macro_f1": macro_f1(pairs),
        "nei_recall": pct(sum(p["verdict"] == "NOT_ENOUGH_INFO" for p in nei_gold), len(nei_gold)),
        "overclaim_rate": pct(sum(p["verdict"] != "NOT_ENOUGH_INFO" for p in nei_gold), len(nei_gold)),
        "uncited_verdicts": pct(sum(not p["evidence"] for p in decisive), len(decisive)),
        "quote_match": pct(sum(quote_found(q, d) for q, d in quotes), len(quotes)),
        "faithful_verdicts": pct(sum("SUPPORTS_VERDICT" in jl[p["id"]] for p in judged_decisive), len(judged_decisive)),
        "citation_precision": pct(sum(l == "SUPPORTS_VERDICT" for j in jl.values() for l in j), sum(len(j) for j in jl.values())),
        "judged_citations": sum(len(j) for j in jl.values()),
        "parse_errors": sum(p["parse_error"] for p in preds),
        "cost_per_claim_usd": round(total_cost / len(preds), 4),
        "avg_seconds": round(sum(p["seconds"] for p in preds) / len(preds), 1),
        "confusion": confusion,
    }


def retrieval_recall(claims, retrieval):
    rows = [c for c in claims if c["gold_titles"] and c["id"] in retrieval]
    hit = sum(any(d["title"] in c["gold_titles"] for d in retrieval[c["id"]]["docs"]) for c in rows)
    return pct(hit, len(rows)), len(rows)


def human_check():
    path = RESULTS / "human_check.csv"
    judged = load_jsonl(RESULTS / "citejudge_rag_cite.jsonl")
    if not path.exists():
        if len(judged) < 20:
            return None
        sample = random.Random(7).sample(judged, 20)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "idx", "claim", "verdict", "cited_text", "human_label"])
            for j in sample:
                w.writerow([j["id"], j["idx"], j["claim"], j["verdict"], j["cited_text"], ""])
        print(f"wrote {path}: fill human_label with SUPPORTS_VERDICT / PARTIAL / IRRELEVANT")
        return None
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8")) if r["human_label"].strip()]
    if not rows:
        return None
    jmap = {(str(j["id"]), str(j["idx"])): j["label"] for j in judged}
    h = [r["human_label"].strip().upper() for r in rows]
    m = [jmap[(r["id"], r["idx"])] for r in rows]
    return {"n": len(rows), "agreement": pct(sum(a == b for a, b in zip(h, m)), len(rows)), "kappa": kappa(h, m)}


def fmt(v, suffix="%"):
    return "n/a" if v is None else f"{v}{suffix}"


def main():
    claims = load_jsonl(DATA / "claims.jsonl")
    retrieval = {r["id"]: r for r in load_jsonl(RESULTS / "retrieval.jsonl")}
    results = [r for r in (score_mode(m, claims, retrieval) for m in MODES) if r]
    recall, recall_n = retrieval_recall(claims, retrieval)
    human = human_check()

    lines = [
        f"Eval set: {len(claims)} FEVER claims ({dict(Counter(c['label'] for c in claims))}).",
        f"Retrieval recall@pages (RAG): {fmt(recall)} on {recall_n} SUPPORTED/REFUTED claims.",
        "",
        "| Mode | n | Accuracy | Macro-F1 | NEI recall | Over-claim on NEI | Uncited verdicts | Quote match | Faithful verdicts | Citation precision | $/claim | s/claim |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['mode']} | {r['n']} | {fmt(r['accuracy'])} | {fmt(r['macro_f1'])} | {fmt(r['nei_recall'])} | "
            f"{fmt(r['overclaim_rate'])} | {fmt(r['uncited_verdicts'])} | {fmt(r['quote_match'])} | "
            f"{fmt(r['faithful_verdicts'])} | {fmt(r['citation_precision'])} | ${r['cost_per_claim_usd']} | {r['avg_seconds']} |"
        )
    if human:
        lines += ["", f"Judge vs human on {human['n']} citations: {human['agreement']}% agreement, Cohen's kappa {human['kappa']}."]
    for r in results:
        lines += ["", f"Confusion ({r['mode']}, rows = gold, cols = predicted):", "",
                  "| gold \\ pred | " + " | ".join(LABELS) + " |", "|---|---|---|---|"]
        for g in LABELS:
            lines.append(f"| {g} | " + " | ".join(str(r["confusion"][g][l]) for l in LABELS) + " |")

    md = "\n".join(lines) + "\n"
    (RESULTS / "summary.md").write_text(md, encoding="utf-8")
    (RESULTS / "summary.json").write_text(
        json.dumps({"retrieval_recall": recall, "modes": results, "human": human}, indent=2), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
