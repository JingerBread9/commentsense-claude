Eval set: 150 FEVER claims ({'NOT_ENOUGH_INFO': 50, 'REFUTED': 50, 'SUPPORTED': 50}).
Retrieval recall@pages (RAG): 99.0% on 100 SUPPORTED/REFUTED claims.

| Mode | n | Accuracy | Macro-F1 | NEI recall | Over-claim on NEI | Uncited verdicts | Quote match | Faithful verdicts | Citation precision | $/claim | s/claim |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rag_cite | 150 | 73.3% | 73.5% | 68.0% | 32.0% | 0.0% | 99.7% | 93.8% | 68.7% | $0.0082 | 2.7 |
| rag_nocite | 150 | 74.7% | 74.8% | 70.0% | 30.0% | 1.0% | 98.5% | 75.8% | 53.6% | $0.0088 | 4.0 |
| web_cite | 60 | 76.7% | 74.8% | 45.0% | 55.0% | 0.0% | 100.0% | 86.0% | 62.2% | $0.1071 | 13.1 |

Confusion (rag_cite, rows = gold, cols = predicted):

| gold \ pred | SUPPORTED | REFUTED | NOT_ENOUGH_INFO |
|---|---|---|---|
| SUPPORTED | 38 | 3 | 9 |
| REFUTED | 1 | 38 | 11 |
| NOT_ENOUGH_INFO | 10 | 6 | 34 |

Confusion (rag_nocite, rows = gold, cols = predicted):

| gold \ pred | SUPPORTED | REFUTED | NOT_ENOUGH_INFO |
|---|---|---|---|
| SUPPORTED | 39 | 3 | 8 |
| REFUTED | 1 | 38 | 11 |
| NOT_ENOUGH_INFO | 10 | 5 | 35 |

Confusion (web_cite, rows = gold, cols = predicted):

| gold \ pred | SUPPORTED | REFUTED | NOT_ENOUGH_INFO |
|---|---|---|---|
| SUPPORTED | 18 | 2 | 0 |
| REFUTED | 0 | 19 | 1 |
| NOT_ENOUGH_INFO | 7 | 4 | 9 |
