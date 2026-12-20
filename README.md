# Comment Sense: claim checking with Claude citations, plus an eval of whether the citations hold up

Select a comment anywhere on the web (YouTube, Reddit, X, news sites). The system pulls out the
factual claims, finds evidence, and returns **Supported / Refuted / Not enough info** for each
claim, with the exact sentence it relied on and a link to the source.

The core of this project is the eval. A fact-checker that cites sources is only useful if the cited
sentences actually back the verdict. So I measured that, on 150 FEVER claims, with and without
Claude's citations API.

**Headline result.** With the same retrieved documents and the same model, turning on the
citations API raised the share of verdicts backed by at least one faithful citation from
**75.8% to 93.8%** (paired on 94 claims: 17 claims improved, 0 got worse, exact McNemar
p = 0.00002). Verdict accuracy stayed the same (73.3% vs 74.7%, within noise).

## Why

Comment Sense started as a Chrome extension for fact-checking YouTube comments. I contacted
100+ creators and ran a test with 10 of them. The main lesson: a verdict is only as
trustworthy as the evidence behind it, and there was no way to measure that. This project
builds the checker on Claude's web search and citations APIs and adds an eval for verdict
accuracy, citation faithfulness, and whether the system says "not enough info" instead of
guessing.

## How it works

```
text ─► 1. extract claims ─► 2. find evidence ─────────────► 3. verdict + citations
        structured output      web: Claude web_search tool      documents sent as paragraph
        (JSON schema)               + fetch pages               blocks, citations enabled;
                               eval: BM25 over a frozen         each citation points to a
                                     Wikipedia corpus           specific paragraph
```

- **Citations and structured output can't be combined in one request**, so claim extraction
  uses a JSON schema, and the verdict step returns cited text plus a final `VERDICT:` line.
- **Paragraph-level documents**: every citation maps to a known paragraph, which makes it
  checkable.
- **Ablation built in**: `--no-citations` sends the same documents and asks the model to quote
  its evidence itself. Same prompt otherwise.

## Results

150 claims from the FEVER dev set, 50 per label, restricted to claims whose gold evidence is a
single sentence on a single Wikipedia page. Verifier: `claude-sonnet-5-5`. Citation judge:
`claude-opus-5-5` (a different model, to reduce self-preference).

| Mode | n | Accuracy | Macro-F1 | NEI recall | Over-claim on NEI | Faithful verdicts | Citation precision | Quote match | $/claim | s/claim |
|---|---|---|---|---|---|---|---|---|---|---|
| RAG + citations API | 150 | 73.3% | 73.5% | 68.0% | 32.0% | **93.8%** | **68.7%** | 99.7% | $0.008 | 2.7 |
| RAG, model quotes itself | 150 | 74.7% | 74.8% | 70.0% | 30.0% | 75.8% | 53.6% | 98.5% | $0.009 | 4.0 |
| Live web search + citations | 60 | 76.7% | 74.8% | 45.0% | 55.0% | 86.0% | 62.2% | 100.0% | $0.107 | 13.1 |

- **Faithful verdicts**: Supported/Refuted verdicts with at least one citation the judge rates
  as enough on its own to justify the verdict.
- **Citation precision**: share of all distinct citations rated that way (the rest are
  "partial" or "irrelevant").
- **Quote match**: cited text found verbatim in the documents the model was given.
- **Retrieval recall**: the gold page was among the retrieved pages for 99 of 100
  Supported/Refuted claims, so the RAG errors below are reasoning errors, not retrieval misses.
- Costs cover the verifier only. The Opus judge added $3.08 for the whole run.

Full tables and confusion matrices: [`results/summary.md`](results/summary.md).
Paired test: `python -m eval.compare`.

### What the numbers say

1. **The citations API makes evidence more reliable, not verdicts more accurate.** Accuracy is
   flat, but faithful verdicts go up 18 points and citation precision goes up 15. The effect
   isn't just more citations: counting only each verdict's first citation, it's 90.6% vs 66.3%.
2. **Hallucinated quotes were not the problem.** When the model quoted on its own, 98.5% of its
   quotes still appeared in the source. The gap is in *which* sentence gets quoted. Without the
   API the model more often picks a sentence that is related but doesn't settle the claim
   (78 "partial" citations vs 51 with the API).
3. **Live web search is 13x the cost for better Supported/Refuted accuracy** (37 of 40 correct
   vs 76 of 100 for RAG). Its 55% over-claim on NEI is mostly a dataset artifact: FEVER's
   "not enough info" means "not in 2017 Wikipedia", and the open web often does have the answer.

### Failure analysis (RAG + citations)

I read every error.

- **Over-claim on NEI (16 claims).** In about 10 of the 16, today's Wikipedia does settle the
  claim (e.g. "Bad Romance is a single by Lady Gaga", "The Bassoon King was written by Rainn
  Wilson in 2008", refuted since the book came out in 2015). FEVER marks these NEI because the
  2017 annotators didn't find the evidence. The other 6 are real errors: the **wrong entity
  was retrieved** ("Winter's Tale" matched Heine's poem, not the film), an **unsupported
  qualifier was ignored** ("Alice Cooper is ... an actor *in Hollywood*"), or the claim was
  ambiguous.
- **Missed verdicts (20 Supported/Refuted claims labeled NEI).** The model is strict about
  using only the documents. It won't say FX is a basic cable network because no document says
  so, and it rejects "Papua was formerly called West Iran" because the page says "West Irian".
  This is the intended trade-off for a fact-checker, but it costs accuracy.
- **Supported/Refuted flips (4).** Three are the model being right about today: Rupert Murdoch
  stepped down as News Corp chairman in 2023, Andrea Pirlo retired, and the 2021 census
  changed a population share.

### Limitations

- **Small sample.** 150 claims gives about ±7 points of uncertainty on accuracy. The
  faithfulness gap is large enough to survive that; the accuracy differences between modes
  are not.
- **Label drift.** FEVER was written against 2017 Wikipedia; the corpus is today's lead
  sections. The analysis above suggests the true accuracy is higher than the table shows,
  but I report the raw numbers rather than relabeling.
- **LLM judge.** Faithfulness is scored by Claude Opus. See the human check below.
- **Claim extraction is not evaluated here.** FEVER claims are already single, clean
  statements. Real comments are messier.
- **Web mode ran on 60 claims**, not 150, to keep cost down.

### Judge vs human check

20 judged citations were sampled for manual labeling in
[`results/human_check.csv`](results/human_check.csv). Fill in `human_label` and rerun
`python -m eval.score` to add agreement and Cohen's kappa to the summary.

## Reproduce

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                # add ANTHROPIC_API_KEY

python -m eval.build_dataset --per-label 50          # FEVER sample + frozen Wikipedia corpus (committed in data/)
python -m eval.run_eval                              # rag_cite + rag_nocite on 150 claims
python -m eval.run_eval --modes web_cite --limit 60  # live web search
python -m eval.judge_citations                       # Opus citation judge
python -m eval.score && python -m eval.compare
pytest -q                                            # offline tests, no API calls
```

Runs resume where they stopped. The full eval cost $12.05 (verifier $8.97, judge $3.08).

## Use it

**Command line**

```bash
python -m claimcheck "Mount Everest grows about 4 millimeters every year."
python -m claimcheck --file examples/comments.txt
```

**Chrome extension** (any site)

```bash
python -m claimcheck.server        # local API on http://127.0.0.1:8765
```

Open `chrome://extensions`, turn on Developer mode, click **Load unpacked**, and pick
`extension/`. Then select text on any page, right-click, and choose **Check claims**. The
side panel shows verdicts, cited quotes, and links. YouTube also gets a button under each
comment.
Claims are checked in parallel with a 30-second limit; any claim not finished in time is
shown as "Not found in time" instead of holding up the rest.

- The API key never reaches the browser. The extension only calls the local server, which
  reads the key from `.env`.
- The extension can't read pages. Selected text arrives through the right-click event, so it
  only needs `contextMenus`, `sidePanel`, and `storage`.

## Repo layout

```
claimcheck/   extract.py  search.py  fetch.py  rag.py  judge.py  pipeline.py  server.py
eval/         build_dataset.py  run_eval.py  judge_citations.py  score.py  compare.py
data/         claims.jsonl (150 FEVER claims)  corpus.jsonl (461 Wikipedia pages)
results/      predictions, judge labels, summary.md
extension/    Manifest V3: right-click + side panel, YouTube buttons
tests/        offline tests with a fake client
```

Settings (env vars): `CLAIMCHECK_MODEL` (default `claude-sonnet-5-5`),
`CLAIMCHECK_JUDGE_MODEL` (`claude-opus-5-5`), `CLAIMCHECK_MAX_SEARCHES` (3),
`CLAIMCHECK_MAX_SOURCES` (4), `CLAIMCHECK_DEADLINE` (30 seconds, extension only).
