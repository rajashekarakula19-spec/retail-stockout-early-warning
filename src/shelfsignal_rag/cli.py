from __future__ import annotations

import argparse
import json

from .evaluate import evaluate
from .index import build_index, index_status


def main() -> None:
    parser = argparse.ArgumentParser(description="ShelfSignal local RAG tools")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build")
    sub.add_parser("status")
    evaluation = sub.add_parser("evaluate")
    evaluation.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    result = build_index() if args.command == "build" else evaluate(generate=args.generate) if args.command == "evaluate" else index_status()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
