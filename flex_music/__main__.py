"""Command line: preview a take, print its commands, or play it on the robot."""

import argparse
import asyncio
import json
from datetime import datetime

from .planner import TAKES, plan


def summary(take, items):
    length_at = {"z": 4, "rest": 1, "move": 6}   # where each item keeps its seconds
    seconds = sum(it[length_at[it[0]]] for it in items if it[0] in length_at)
    notes = sum(it[0] == "z" for it in items)
    chords = sum(it[0] == "move" for it in items)
    return f"{take}: {notes} notes, {chords} chords, about {seconds:.0f} s"


def confirm():
    input("Path clear (see README), no tip mounted? Enter to home and play, Ctrl-C to stop ")


def main():
    parser = argparse.ArgumentParser(prog="flex_music", description=__doc__)
    parser.add_argument("--take", choices=list(TAKES), default="medley")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--preview", metavar="WAV", help="write a sound preview, no robot")
    action.add_argument("--dry-run", action="store_true", help="print the robot commands, no robot")
    action.add_argument("--play", metavar="HOST", help="play on the Flex at this address")
    parser.add_argument("--no-lights", action="store_true", help="leave the rail lights alone")
    parser.add_argument("--yes", action="store_true", help="do not ask before moving")
    args = parser.parse_args()

    z0, _, items = plan(args.take)
    print(summary(args.take, items))
    if args.preview:
        from .preview import render_take
        render_take(args.take, z0, items, args.preview)
    elif args.dry_run:
        from .player import check_items, to_commands
        check_items(items)
        for name, params in to_commands(items, "PIPETTE", lights=not args.no_lights):
            print(name, json.dumps(params))
    elif args.play:
        from .player import play_take
        log = f"flex_take_{args.take}_robot_{datetime.now():%Y%m%d-%H%M%S}.csv"
        asyncio.run(play_take(args.play, args.take, z0, items, lights=not args.no_lights,
                              confirm=None if args.yes else confirm, log_path=log))


if __name__ == "__main__":
    main()
