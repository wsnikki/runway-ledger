"""The `ledger` command."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional

from ledger import __version__, paths, sources


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ledger",
        description="Runway Ledger. Ask why a US runway is flagged, and get the path: last reported "
                    "condition, owner, federal grants, and the rule that fired.",
    )
    parser.add_argument("--version", action="version", version="runway-ledger %s" % __version__)
    parser.add_argument("--store", type=Path, default=paths.STORE, help="the Relate store file (default: runway-ledger.rl in the project folder)")
    commands = parser.add_subparsers(dest="command", metavar="command")

    build = commands.add_parser("build", help="download the FAA files and write the graph")
    build.add_argument("--cycles", help="data cycles to load, comma-separated ISO dates (default: %s)" % ",".join(sources.DEFAULT_CYCLES))
    build.add_argument("--years", help="grant fiscal years to load, comma-separated (default: %s)" % ",".join(map(str, sources.DEFAULT_YEARS)))
    build.add_argument("--raw", type=Path, default=paths.RAW, help="where downloads are kept (default: data/raw)")
    build.add_argument("--offline", action="store_true", help="use only files already in the raw folder")

    check = commands.add_parser("check", help="run the rules and store each breach as a Finding")
    commands.add_parser("stats", help="print the numbers of the store")

    ask = commands.add_parser("ask", help="run the fixed questions, or one of them")
    ask.add_argument("number", nargs="?", help="the id of one question (default: all)")
    ask.add_argument("--questions", type=Path, default=paths.QUESTIONS, help="the questions file (default: questions/questions.yaml)")

    why = commands.add_parser("why", help="print the evidence path of one runway")
    why.add_argument("airport", help="airport code, for example ENA or KENA")
    why.add_argument("runway", help="runway, for example 02L/20R")

    picture = commands.add_parser("picture", help="write one SVG picture of the path of one runway")
    picture.add_argument("airport", help="airport code, for example ENA or KENA")
    picture.add_argument("runway", help="runway, for example 02L/20R")
    picture.add_argument("-o", "--output", type=Path, help="the SVG file to write (default: docs/pictures/<airport>-<runway>.svg)")

    flagged = commands.add_parser("flagged", help="list runways that break a rule, to pick one for `why`")
    flagged.add_argument("rule", nargs="?", default="R1", help="rule id (default: R1)")
    flagged.add_argument("--limit", type=int, default=15, help="how many to list (default: %(default)s)")

    agent = commands.add_parser("agent-check", help="ask one question through Relate's MCP server (needs the relate tool)")
    agent.add_argument("--relate", default="relate", help="the Relate command-line tool (default: relate on the PATH)")

    for command in (build, check):
        command.add_argument("--classes", type=Path, default=paths.CLASSES, help="the classes file (default: ontology/classes.yaml)")
        command.add_argument("--rules", type=Path, default=paths.RULES, help="the rules file (default: ontology/rules.yaml)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    from ledger import agent, ask, build, check, grants, graph, nasr, ontology, picture, stats, why

    try:
        if args.command == "build":
            build.build(
                store=args.store, raw_dir=args.raw, cycles=sources.parse_cycles(args.cycles),
                years=sources.parse_years(args.years), classes_path=args.classes, rules_path=args.rules,
                offline=args.offline,
            )
            print("Next: ledger check")
            return 0
        if args.command == "check":
            check.check(args.store, args.classes, args.rules)
            return 0
        if args.command == "stats":
            stats.stats(args.store)
            return 0
        if args.command == "ask":
            return ask.ask(args.store, args.questions, args.number)
        if args.command == "why":
            return why.why(args.store, args.airport, args.runway)
        if args.command == "picture":
            return picture.picture(args.store, args.airport, args.runway, args.output)
        if args.command == "flagged":
            return why.flagged(args.store, args.rule, args.limit)
        if args.command == "agent-check":
            return agent.agent_check(args.store, args.relate)
    except (build.BuildError, graph.StoreError, ontology.OntologyError, ask.QuestionError,
            nasr.NasrError, grants.GrantError, sources.SourceError, ValueError) as error:
        print("ledger: %s" % error, file=sys.stderr)
        return 1
    except BrokenPipeError:
        # The reader went away, as in `ledger why ... | head`. Not an error.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
