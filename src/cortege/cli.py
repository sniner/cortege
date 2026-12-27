"""Command line interface."""

import argparse
import logging
import sys
from pathlib import Path

from threnody.scan import Refusal, resolve_only

from .albumfile import NAME
from .describe import Change, describe, files

log = logging.getLogger("cortege")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cortege", description="A radio station for your own music library."
    )
    parser.add_argument(
        "--library",
        type=Path,
        required=True,
        metavar="DIR",
        help="the music library: a folder per artist with a folder per album in it",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="log only problems")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    p = commands.add_parser(
        "describe",
        help=f"write an {NAME} for every album",
        description=(
            f"Write an {NAME} into every album folder that has none, with the titles, "
            "names, dates and genres from the tags of the audio files. In an existing "
            f"{NAME}, only new and renamed files are entered; everything else stays "
            "as it is. Audio files are never changed."
        ),
    )
    p.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="show what would be written, write nothing",
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        metavar="DIR",
        help="write the files below DIR instead of into the library",
    )
    p.add_argument(
        "--only",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="only this folder of the library (relative to it); may be repeated",
    )
    p.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=4,
        help="files read in parallel (default: 4)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    level = logging.WARNING if args.quiet else logging.INFO
    logging.basicConfig(level=level, format="%(message)s", stream=sys.stderr)
    return run_describe(args)


def run_describe(args: argparse.Namespace) -> int:
    library: Path = args.library
    if not library.is_dir():
        log.error("%s: no such directory, check that the share is mounted", library)
        return 2
    try:
        only = resolve_only(library, frozenset(args.only), frozenset())
    except Refusal as e:
        log.error("%s", e)
        return 2
    changes = describe(library, only=only, jobs=max(1, args.jobs))
    failed = 0
    for change in changes:
        report(change)
        if change.writes and not args.dry_run:
            failed += not write(change, args.output or library)
    print(verdict(changes, args.dry_run, failed))
    return 1 if failed or any(c.problems for c in changes) else 0


def report(change: Change) -> None:
    for problem in change.problems:
        log.warning("%s: %s", change.folder, problem)
    if change.new and change.file:
        log.info("new: %s, %s", change.folder, files(len(change.file.album.tracks)))
    for old, new in change.renamed:
        log.info("renamed: %s: %s, was %s", change.folder, new, old)
    for name in change.added:
        log.info("added: %s: %s", change.folder, name)


def write(change: Change, target: Path) -> bool:
    assert change.file is not None
    path = target / change.folder / NAME
    try:
        if not path.parent.is_dir():
            path.parent.mkdir(parents=True)
        change.file.save(path)
    except OSError as e:
        log.error("%s: not written, %s", path, e.strerror or e)
        return False
    return True


def verdict(changes: list[Change], dry_run: bool, failed: int) -> str:
    new = sum(c.new for c in changes)
    completed = sum(c.writes and not c.new for c in changes)
    problems = sum(bool(c.problems) for c in changes)
    text = (
        f"{len(changes):,} album{'' if len(changes) == 1 else 's'}: {new:,} without {NAME} until now, "
        f"{completed:,} with new or renamed files, "
        f"{len(changes) - new - completed:,} unchanged"
    )
    if problems:
        text += f"; {problems:,} with problems, see the warnings above"
    if failed:
        text += f"; {failed:,} could not be written, see the errors above"
    return f"dry run, nothing written: {text}" if dry_run else text
