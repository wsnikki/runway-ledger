"""The `ledger` command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

from ledger import __version__, paths, sources


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ledger",
        description="Runway Ledger. Ask why a US runway is flagged, and get the path: last reported "
                    "condition, owner, federal grants, the sentence that names the runway, and the rule that fired. "
                    "Only `build` writes the store. Every other command opens it read-only.",
    )
    parser.add_argument("--version", action="version", version="runway-ledger %s" % __version__)
    parser.add_argument("--store", type=Path, default=paths.STORE, help="the Relate store file (default: runway-ledger.rl in the project folder)")
    commands = parser.add_subparsers(dest="command", metavar="command")

    build = commands.add_parser("build", help="read the sources and write the graph (the only command that writes)")
    build.add_argument("--cycles", help="data cycles to load, comma-separated ISO dates (default: %s)" % ",".join(sources.DEFAULT_CYCLES))
    build.add_argument("--years", help="grant fiscal years to load, comma-separated (default: %s)" % ",".join(map(str, sources.DEFAULT_YEARS)))
    build.add_argument("--raw", type=Path, default=paths.RAW, help="where FAA downloads are kept (default: data/raw)")
    build.add_argument("--offline", action="store_true", help="use only files already on disk; fetch nothing")
    build.add_argument("--awards", type=Path, default=paths.AWARDS, help="the committed copy of the USAspending award records (default: data/usaspending-awards.jsonl)")
    build.add_argument("--refresh-awards", action="store_true", help="fetch every award record again from USAspending.gov and rewrite the copy")
    build.add_argument("--block-grant-states", type=Path, default=paths.BLOCK_GRANT_STATES, help="the list of state block grant states (default: data/state-block-grant-states.yaml)")

    check = commands.add_parser("check", help="run every rule again, read-only, and compare with the store")
    stats = commands.add_parser("stats", help="print the numbers of the store, on one screen")
    stats.add_argument("--full", action="store_true", help="every node label and link type, the source files, grants by year, grade changes, owners")

    ask = commands.add_parser("ask", help="run the author's questions that are written so far, or one of them")
    ask.add_argument("number", nargs="?", help="the id of one question (default: all)")
    ask.add_argument("--questions", type=Path, default=paths.QUESTIONS, help="the questions file (default: questions/questions.yaml)")

    why = commands.add_parser("why", help="say why a runway is flagged; with no runway, list the runways of the airport")
    why.add_argument("airport", help="airport code, for example APV or KAPV")
    why.add_argument("runway", nargs="?", help="runway, for example 08/26 (default: list the airport's runways)")
    why.add_argument("--full", action="store_true", help="every grant, the evidence of each finding, and the paths")

    picture = commands.add_parser("picture", help="write one SVG picture of the path of one runway")
    picture.add_argument("airport", help="airport code, for example APV or KAPV")
    picture.add_argument("runway", help="runway, for example 08/26")
    picture.add_argument("-o", "--output", type=Path, help="the SVG file to write (default: docs/pictures/<airport>-<runway>.svg)")

    flagged = commands.add_parser("flagged", help="list what a rule flags, to pick one for `why`")
    flagged.add_argument("rule", nargs="?", default="R1", help="rule id or name (default: R1)")
    flagged.add_argument("--limit", type=int, default=15, help="how many to list (default: %(default)s)")

    brief = commands.add_parser("brief", help="one state on one page: its poor paved runways in six groups, each with the sentence or the reason")
    brief.add_argument("state", help="the state, by its two-letter code or its name, for example CA or California")
    brief.add_argument("-o", "--output", type=Path, help="write the brief to this file instead of printing it")

    agent = commands.add_parser("agent-check", help="ask one question through Relate's MCP server (needs the relate tool)")
    agent.add_argument("--relate", default="relate", help="the Relate command-line tool (default: relate on the PATH)")

    evidence = commands.add_parser("evidence", help="one runway as JSON: the three link states, each quoted sentence, readings, findings")
    evidence.add_argument("airport", help="airport code, for example APV or KAPV")
    evidence.add_argument("runway", help="runway, for example 08/26")
    evidence.add_argument("--json", action="store_true", help="JSON is the only form this command prints; the flag is accepted and changes nothing")

    commands.add_parser("mcp", help="serve three read-only tools to an agent over MCP on stdin and stdout")

    export_web = commands.add_parser("export-web", help="write the data files of the live page in docs/demo (reads the store, never changes it)")
    export_web.add_argument("--out", type=Path, help="the folder to write data.json and numbers.json into (default: docs/demo)")

    for command in (build, check):
        command.add_argument("--classes", type=Path, default=paths.CLASSES, help="the classes file (default: ontology/classes.yaml)")
        command.add_argument("--rules", type=Path, default=paths.RULES, help="the rules file (default: ontology/rules.yaml)")
    for command in (why, flagged, stats, check):
        command.add_argument("--format", choices=("text", "json"), default="text", help="text for a person, json for a program (default: text)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    from ledger import agent, ask, awards, build, check, grants, graph, nasr, ontology, picture, stats, why

    quiet = lambda line: None
    try:
        if args.command == "build":
            build.build(
                store=args.store, raw_dir=args.raw, cycles=sources.parse_cycles(args.cycles),
                years=sources.parse_years(args.years), classes_path=args.classes, rules_path=args.rules,
                offline=args.offline, awards_path=args.awards, block_states_path=args.block_grant_states,
                refresh_awards=args.refresh_awards,
            )
            print("Next: ledger check")
            return 0
        if args.command == "check":
            report = check.check(args.store, args.classes, args.rules, say=quiet if args.format == "json" else print)
            if args.format == "json":
                print(json.dumps(report, indent=2))
            return 0 if report["ok"] else 1
        if args.command == "stats":
            numbers = stats.stats(args.store, say=quiet if args.format == "json" else print, full=args.full)
            if args.format == "json":
                print(json.dumps(why.to_plain(numbers), indent=2))
            return 0
        if args.command == "ask":
            return ask.ask(args.store, args.questions, args.number)
        if args.command == "why":
            return why.why(args.store, args.airport, args.runway, full=args.full, fmt=args.format)
        if args.command == "picture":
            return picture.picture(args.store, args.airport, args.runway, args.output)
        if args.command == "flagged":
            return why.flagged(args.store, args.rule, args.limit, fmt=args.format)
        if args.command == "brief":
            from ledger import brief
            return brief.brief(args.store, args.state, args.output)
        if args.command == "agent-check":
            return agent.agent_check(args.store, args.relate)
        if args.command == "export-web":
            from ledger import export_web
            try:
                export_web.export_web(args.store, args.out or export_web.OUT)
            except export_web.ExportError as error:
                print("ledger: %s" % error, file=sys.stderr)
                return 1
            return 0
        if args.command == "evidence":
            from ledger import evidence
            return evidence.evidence(args.store, args.airport, args.runway)
        if args.command == "mcp":
            from ledger import mcp_server
            return mcp_server.serve(args.store)
    except (build.BuildError, graph.StoreError, ontology.OntologyError, ask.QuestionError,
            nasr.NasrError, grants.GrantError, sources.SourceError, awards.AwardError, ValueError) as error:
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
