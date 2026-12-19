"""CLI: python -m claimcheck "comment text"  |  python -m claimcheck --file examples/comments.txt"""
import argparse
import sys

from . import pipeline

ICON = {"SUPPORTED": "[SUPPORTED]", "REFUTED": "[REFUTED]", "NOT_ENOUGH_INFO": "[NOT ENOUGH INFO]"}


def show(output):
    print(f"\nComment: {output['comment']}\n")
    if not output["claims"]:
        print("No check-worthy claims found.")
    for i, c in enumerate(output["claims"], 1):
        print(f"{i}. {c['claim']}")
        print(f"   {ICON[c['verdict']]}  {c['explanation'][:300]}")
        seen = set()
        for e in c["evidence"]:
            key = (e["url"], e["cited_text"])
            if key in seen:
                continue
            seen.add(key)
            print(f'     > "{e["cited_text"][:200]}"')
            print(f"       {e['url']}")
        print()
    u = output["usage"]
    print(
        f"tokens in/out: {u.get('input_tokens', 0)}/{u.get('output_tokens', 0)}, "
        f"web searches: {u.get('web_search_requests', 0)}, time: {output['seconds']}s"
    )


def main():
    ap = argparse.ArgumentParser(prog="claimcheck")
    ap.add_argument("comment", nargs="?", help="comment text")
    ap.add_argument("--file", help="file with one comment per line")
    ap.add_argument("--no-citations", action="store_true", help="ablation: model quotes evidence itself")
    ap.add_argument("--out", default="runs", help="folder for JSON results")
    args = ap.parse_args()

    if args.file:
        comments = [l.strip() for l in open(args.file, encoding="utf-8") if l.strip()]
    elif args.comment:
        comments = [args.comment]
    else:
        ap.error("give a comment or --file")

    for comment in comments:
        output = pipeline.run(comment, use_citations=not args.no_citations)
        show(output)
        print(f"saved: {pipeline.save(output, args.out)}\n")


if __name__ == "__main__":
    sys.exit(main())
