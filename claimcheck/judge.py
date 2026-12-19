"""Step 3: verdict + citations.

Citations are incompatible with structured outputs, so the verdict comes back
as a final line `VERDICT: <LABEL>` that we parse. With citations ON, evidence
comes from the API's content_block_location citations. With citations OFF
(the ablation), the model quotes evidence itself as `> "..." [doc N]` lines,
and we parse those instead. Same prompt otherwise, so the two are comparable.
"""
import re

from . import config

INSTRUCTIONS = """Decide whether the documents above support or refute this claim:

<claim>{claim}</claim>

Labels:
- SUPPORTED: the documents directly confirm the claim.
- REFUTED: the documents directly contradict the claim.
- NOT_ENOUGH_INFO: the documents do not directly address it, are too weak,
  or conflict without a clear answer. Use this rather than guessing.

Write a short explanation (2-4 sentences) grounded only in the documents.
{evidence_rule}
End with exactly one line: VERDICT: SUPPORTED | REFUTED | NOT_ENOUGH_INFO"""

RULE_CITE = "Base every factual statement on the documents so it can be cited."
RULE_QUOTE = (
    "Before the verdict, list the evidence you relied on, one quote per line, as\n"
    '> "exact sentence copied from a document" [doc N]\n'
    "where N is the document number (starting at 0)."
)

VERDICT_RE = re.compile(r"VERDICT:\s*\**\s*(SUPPORTED|REFUTED|NOT_ENOUGH_INFO)", re.I)
QUOTE_RE = re.compile(r'^>\s*"(.+?)"\s*\[doc\s*(\d+)\]', re.M)


def judge_claim(client, claim: str, docs: list, usage: dict, use_citations: bool = True):
    if not docs:
        return {
            "verdict": "NOT_ENOUGH_INFO",
            "explanation": "No sources could be retrieved.",
            "evidence": [],
            "parse_error": False,
            "skipped": True,
        }
    content = [_doc_block(d, use_citations) for d in docs]
    rule = RULE_CITE if use_citations else RULE_QUOTE
    content.append({"type": "text", "text": INSTRUCTIONS.format(claim=claim, evidence_rule=rule)})
    response = client.messages.create(
        model=config.MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": content}],
    )
    config.add_usage(usage, response)
    return parse_judgment(response, docs, use_citations)


def _doc_block(doc, use_citations):
    if use_citations:
        source = {
            "type": "content",
            "content": [{"type": "text", "text": c} for c in doc["chunks"]],
        }
    else:
        source = {"type": "text", "media_type": "text/plain", "data": "\n\n".join(doc["chunks"])}
    return {
        "type": "document",
        "source": source,
        "title": doc["title"] or doc["url"],
        "context": f"URL: {doc['url']}",
        "citations": {"enabled": use_citations},
    }


def parse_judgment(response, docs, use_citations=True):
    text_parts, evidence = [], []
    for block in response.content:
        if getattr(block, "type", None) != "text":
            continue
        text_parts.append(block.text)
        for c in getattr(block, "citations", None) or []:
            if getattr(c, "type", None) != "content_block_location":
                continue
            d = docs[c.document_index]
            evidence.append(
                {
                    "doc_index": c.document_index,
                    "url": d["url"],
                    "cited_text": c.cited_text,
                    "start_block": c.start_block_index,
                    "end_block": c.end_block_index,
                    "claim_text": block.text.strip(),  # the sentence this citation backs
                }
            )
    full = "".join(text_parts)
    if not use_citations:
        for quote, idx in QUOTE_RE.findall(full):
            i = int(idx)
            evidence.append(
                {
                    "doc_index": i,
                    "url": docs[i]["url"] if i < len(docs) else None,
                    "cited_text": quote,
                    "start_block": None,
                    "end_block": None,
                    "claim_text": None,
                }
            )
    matches = VERDICT_RE.findall(full)
    verdict = matches[-1].upper() if matches else "NOT_ENOUGH_INFO"
    explanation = VERDICT_RE.sub("", full).strip()
    return {
        "verdict": verdict,
        "explanation": explanation,
        "evidence": evidence,
        "parse_error": not matches,
        "skipped": False,
    }
