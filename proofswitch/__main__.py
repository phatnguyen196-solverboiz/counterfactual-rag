import argparse
from dataclasses import asdict
import json

from .engine import DEFAULT_K, DEFAULT_QUERY, Lab
from .evaluation import evaluate


def main():
    parser = argparse.ArgumentParser(description="Audit what the answer depends on.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("cases", help="list the fictional applications")
    audit = commands.add_parser("audit", help="retrieve evidence and audit a decision")
    audit.add_argument("case", help="application ID, as shown by the cases command")
    audit.add_argument("--query", default=DEFAULT_QUERY)
    audit.add_argument("--top-k", default=DEFAULT_K, type=int)
    audit.add_argument("--remove", action="append", default=[], metavar="SOURCE")
    audit.add_argument("--flip", action="append", default=[], metavar="SOURCE")
    audit.add_argument("--json", action="store_true")
    bench = commands.add_parser("benchmark", help="compare the auditor with a rank-first baseline")
    bench.add_argument("--json", action="store_true")
    serve = commands.add_parser("serve", help="serve the local audit workbench")
    serve.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    try:
        lab = Lab()
        if args.command == "cases":
            for case in lab.cases.values():
                print(f"{case.id:<12} {case.name}")
        elif args.command == "audit":
            report = lab.audit(args.case, args.query, args.top_k, tuple(args.remove), tuple(args.flip))
            if args.json:
                record = asdict(report)
                record.update(answer=report.current.answer, case=args.case, query=args.query, top_k=args.top_k)
                print(json.dumps(record, indent=2))
            else:
                print(f"{lab.cases[args.case].name} | {report.baseline.verdict.upper()} -> {report.current.verdict.upper()}")
                print(report.current.answer)
                print("Minimal proofs:", report.proofs or "none")
                print("Smallest verdict changes by removal:", report.breaks or "none")
                if report.restorations:
                    print("Restore one edited source with all other edits held fixed")
                    for restoration in report.restorations:
                        print(f"  {restoration.source}: {report.current.verdict} -> {restoration.verdict}")
                print("Single-source interventions on original retrieval")
                print(f"{'Source':<8} {'BM25':>7}  {'Remove':<12} {'Replace'}")
                for hit, impact in zip(report.hits, report.impacts):
                    print(f"{impact.source:<8} {hit.score:7.3f}  {impact.without:<12} {impact.flipped or '-'}")
        elif args.command == "benchmark":
            results = evaluate(lab)
            if args.json:
                print(json.dumps(results, indent=2))
            else:
                for mode, metrics in results["metrics"].items():
                    print(mode.title())
                    for metric, counts in metrics.items():
                        print(f"  {metric.replace('_', ' '):<24} {counts['correct']}/{counts['total']}")
            return int(any(counts["correct"] != counts["total"] for counts in results["metrics"]["audit"].values()))
        else:
            from .web import run
            if not 1 <= args.port <= 65535:
                raise ValueError("Port must be between 1 and 65535")
            run(lab, args.port)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
