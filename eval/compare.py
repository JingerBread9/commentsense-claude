"""Paired comparison of citation faithfulness: rag_cite vs rag_nocite.

Both modes see the same retrieved documents, so each claim is a matched pair.
Reports an exact McNemar test on "verdict has >=1 faithful citation", and
first-citation faithfulness, which controls for citations-per-verdict.

    python -m eval.compare
"""
import math

from eval.run_eval import RESULTS, load_jsonl


def faithful_by_id(mode):
    preds = {p["id"]: p for p in load_jsonl(RESULTS / f"preds_{mode}.jsonl")}
    labels, first = {}, {}
    for j in load_jsonl(RESULTS / f"citejudge_{mode}.jsonl"):
        labels.setdefault(j["id"], []).append(j["label"])
        if j["idx"] == 0:
            first[j["id"]] = j["label"] == "SUPPORTS_VERDICT"
    decisive = {i for i, p in preds.items() if p["verdict"] in ("SUPPORTED", "REFUTED") and i in labels}
    return {i: "SUPPORTS_VERDICT" in labels[i] for i in decisive}, first, labels


def mcnemar_exact(b, c):
    n, k = b + c, min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


def main():
    a, a_first, a_lab = faithful_by_id("rag_cite")
    b, b_first, b_lab = faithful_by_id("rag_nocite")
    both = [i for i in a if i in b]
    only_a = sum(a[i] and not b[i] for i in both)
    only_b = sum(b[i] and not a[i] for i in both)
    print(f"Paired claims (decisive in both modes): {len(both)}")
    print(f"  faithful only with citations ON : {only_a}")
    print(f"  faithful only with citations OFF: {only_b}")
    print(f"  exact McNemar p = {mcnemar_exact(only_a, only_b):.5f}")
    for name, first, lab, dec in (("rag_cite", a_first, a_lab, a), ("rag_nocite", b_first, b_lab, b)):
        ids = [i for i in dec if i in first]
        avg = sum(len(lab[i]) for i in dec) / len(dec)
        print(f"{name}: first-citation faithful {100 * sum(first[i] for i in ids) / len(ids):.1f}% "
              f"(n={len(ids)}), avg citations per verdict {avg:.2f}")


if __name__ == "__main__":
    main()
