"""Play a planned take on an Opentrons Flex through PyLabRobot's public API."""

import asyncio

from pylabrobot.opentrons import Flex
from pylabrobot.opentrons.flex.envelope import FlexEnvelope
from pylabrobot.resources.coordinate import Coordinate
from pylabrobot.resources.opentrons.flex_deck import FlexDeck

from .motors import SPEED_CAP, XMAX, XMIN, YMAX, YMIN, Z_MAX, Z_MIN, Z_SPEED_MAX
from .planner import START
from .robot_log import dismiss_run, save_robot_timing

EPS = 1e-6


def check_items(items):
    """Refuse a take that leaves the safe window or exceeds a speed cap.

    Queued moves go straight to the robot, so nothing else checks them.
    """
    envelope = FlexEnvelope()
    for it in items:
        if it[0] == "z":
            (x, y), z, speeds = it[5], it[2], {"z": it[3]}
        elif it[0] == "move":
            x, y, z, speeds = it[2], it[3], it[4], it[7]
        else:
            continue
        inside = (XMIN - EPS <= x <= XMAX + EPS and YMIN - EPS <= y <= YMAX + EPS
                  and Z_MIN - EPS <= z <= Z_MAX + EPS)
        if not inside:
            raise ValueError(f"{it[1]}: ({x}, {y}, {z}) is outside the safe window")
        for axis, speed in speeds.items():
            cap = Z_SPEED_MAX if axis == "z" else SPEED_CAP[axis]
            if speed > cap + EPS:
                raise ValueError(f"{it[1]}: {axis} at {speed:.1f} mm/s is above {cap} mm/s")
        envelope.check_bounds(Coordinate(x, y, z))
        envelope.check_eight_channel(Coordinate(x, y, z), partial=True)


def direct_move(pipette_id, x, y, z, speed):
    """One note or chord: a straight line at one speed.

    `head.move_to_position` may arc up first, which would play other notes.
    """
    return ("moveToCoordinates", {
        "pipetteId": pipette_id,
        "coordinates": {"x": x, "y": y, "z": z},
        "forceDirect": True,
        "speed": speed,
    })


def to_commands(items, pipette_id, lights=True):
    """The take as a list of (command, params) for `Flex.send_command`."""
    commands = []
    for it in items:
        if it[0] == "z":
            commands.append(direct_move(pipette_id, it[5][0], it[5][1], it[2], it[3]))
        elif it[0] == "move":
            commands.append(direct_move(pipette_id, it[2], it[3], it[4], it[5]))
        elif it[0] == "rest":
            commands.append(("waitForDuration", {"seconds": it[1]}))
        elif it[0] == "lights" and lights:
            commands.append(("setRailLights", {"on": it[1]}))
    return commands


async def play_commands(flex, commands, timeout=300):
    """Queue everything ahead, so the robot keeps the time, and return when it is finished."""
    for name, params in commands[:-1]:
        await flex.send_command(name, params, wait=False)
    name, params = commands[-1]
    await flex.send_command(name, params, timeout=timeout)


async def play_take(host, take, z0, items, lights=True, confirm=None, log_path=None):
    """Home, move to the start position and play. Releases the robot in every case.

    `confirm` is called after the checks and before anything moves. `log_path` saves the
    robot's own start and end time of every command as CSV.
    """
    check_items(items)
    flex = Flex(deck=FlexDeck(), host=host)
    run_id, home_at_end = None, False
    try:
        await asyncio.wait_for(flex.connect(), timeout=20)
        await flex.create_run()
        run_id = flex.run_id       # stop() and cancel_run() clear it
        await flex.initialize()
        head = flex.right
        if head is None or head.channels != 8:
            raise RuntimeError("expected an 8-channel pipette on the right mount")
        if any(tip is not None for tip in head.get_mounted_tips()):
            raise RuntimeError("a tip is mounted; play without tips")
        if confirm is not None:
            confirm()
        home_at_end = True
        await flex.home()
        if lights:
            await flex.set_rail_lights(False)
        x, y = START[take]
        await head.move_to_position(x=x, y=y, z=z0)
        await asyncio.sleep(2.0)
        print("playing ...")
        await play_commands(flex, to_commands(items, head.pipette_id, lights))
        await asyncio.sleep(1.5)   # let the last chord ring before homing
        print("finished")
    except (KeyboardInterrupt, asyncio.CancelledError):
        home_at_end = False
        raise
    finally:
        if run_id and log_path:
            try:
                await asyncio.to_thread(save_robot_timing, host, run_id, log_path)
                print(f"robot timing: {log_path}")
            except Exception as error:
                print(f"could not save the robot timing: {error}")
        try:
            if home_at_end:
                await flex.stop()          # home and release
            else:                          # interrupted, or nothing moved yet: do not move
                await flex.cancel_run()
                await flex.disconnect()
        finally:
            if run_id:
                await asyncio.to_thread(dismiss_run, host, run_id)
