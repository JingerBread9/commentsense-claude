# claimcheck

Claim verification for YouTube comments, rebuilt on the Claude API (Comment Sense v2).

```
comment ──► 1. extract claims ──► 2. web search ──► 3. fetch pages ──► 4. verdict + citations
            (forced tool, JSON)    (web_search tool)   (paragraph chunks)   (content_block_location)
```

Each claim gets `SUPPORTED`, `REFUTED`, or `NOT_ENOUGH_INFO`, the exact cited paragraph, and the source URL.

## Background

This is v2 of [Comment Sense](https://github.com/JingerBread9/CommentSense), a Chrome extension
I built to fact-check YouTube comments with the GPT API. I contacted 100+ creators and ran a
10-creator test. The main lesson: a verdict is only as trustworthy as the evidence behind it,
and v1 had no way to measure that. v2 rebuilds the core on Claude's web search and citations
APIs and adds an eval that scores verdict accuracy, citation faithfulness, and whether the
system says "not enough info" instead of guessing.

## Run

```bash
pip install -r requirements.txt
cp .env.example .env   # then put your key in .env
python -m claimcheck "Mount Everest grows about 4 millimeters every year."
python -m claimcheck --file examples/comments.txt
python -m claimcheck --file examples/comments.txt --no-citations   # ablation
pytest -q                                                            # offline tests
```

Every run is saved to `runs/*.json` with all intermediate steps (queries, sources seen,
documents sent, citations), so the eval can re-score without calling the API again.

## Design notes

- **Citations vs structured output.** The API rejects citations combined with structured
  output, so claim extraction uses a forced tool call (JSON) and the judge step returns
  text with citations plus a final `VERDICT:` line that is parsed.
- **Paragraph-level documents.** Pages are sent as custom-content documents (one block per
  paragraph), so every citation maps to a known paragraph. This makes faithfulness scoring simple.
- **Fallback.** If a page can't be fetched, the short `cited_text` snippets from the search
  step are used as the document, marked `kind: "snippet"`.
- **Ablation.** `--no-citations` sends the same documents without citations and asks the model to
  quote evidence itself. Same prompt otherwise, so the two modes are comparable in the eval.

## Settings (env vars)

`CLAIMCHECK_MODEL` (default `claude-sonnet-5-5`), `CLAIMCHECK_MAX_CLAIMS` (5),
`CLAIMCHECK_MAX_SEARCHES` (3 per claim), `CLAIMCHECK_MAX_SOURCES` (4), `CLAIMCHECK_MAX_DOC_CHARS` (12000).

## Eval

Coming on Day 3: verdict accuracy, citation faithfulness (LLM judge + human check on 20),
and NOT_ENOUGH_INFO handling on 30 to 50 hand-labeled claims.
