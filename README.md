# flex-music

Christmas songs played by the motors of an Opentrons Flex, controlled with
[PyLabRobot](https://github.com/PyLabRobot/pylabrobot). There is no speaker: every note is the sound
of a motor moving at the right speed.

Two takes:

- `medley`: Jingle Bells, We Wish You a Merry Christmas, O Christmas Tree (about 55 s)
- `silent`: Silent Night (about 24 s)

All melodies are in the public domain.

## How it works

- **Speed is pitch.** Z sounds at 13.33 Hz per mm/s, X at 2.51 and Y at 2.50.
- **Distance is length.** A longer move at the same speed is a longer note.
- **A diagonal move is a chord.** Each axis sings its own note.
- **The robot keeps the time.** All moves are queued ahead, so the network adds no gaps.

A note is one straight move, sent with PyLabRobot's public `Flex.send_command`:

```python
await flex.send_command("moveToCoordinates", {
    "pipetteId": head.pipette_id,
    "coordinates": {"x": x, "y": y, "z": z},
    "forceDirect": True,
    "speed": speed,
}, wait=False)
```

`head.move_to_position` does not fit here. It may arc up first, which plays other notes, and it waits
for every move to finish, which can leave gaps.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[preview]'
```

This installs PyLabRobot from its `main` branch, pinned to the commit this was tested with.

## Use

```bash
.venv/bin/python -m flex_music --take silent                      # summary only
.venv/bin/python -m flex_music --take silent --preview out.wav    # hear it, no robot
.venv/bin/python -m flex_music --take silent --dry-run            # print the robot commands
.venv/bin/python -m flex_music --take silent --play ROBOT_IP      # play it on the robot
```

Only `--play` connects to a robot. It asks before anything moves. Ctrl-C stops the run without homing.

## Before you play it on a robot

The program does not know what is on your deck. The chords move sideways in a straight line and do not
lift over anything.

- Use an 8-channel pipette on the right mount, with no tips. The pitches and heights were measured with
  a 50 µL 8-channel.
- The nozzles go down to 100 mm above the deck. An empty deck is safest.
- With labware on the deck, keep it below these heights (15 mm margin included):

| Slots | `medley` | `silent` |
|---|---|---|
| A2, B2 | 85 mm | 91 mm |
| D1 | 85 mm | not crossed |
| C1, C2 | 120 mm | not crossed |
| B3, C3 | not crossed | 135 mm |
| A1, A3, B1, D2, D3 | not crossed | not crossed |

The table covers the nozzles during the music, not the rest of the pipette or the moves before and after
it. Keep a hand near the stop button on the first run.

Speeds stay well below the robot's limits and the default accelerations are never changed. The program
refuses a take that leaves the safe window.

## Status

The original script played both takes on a Flex (robot software 8.8.1) on 17 December 2026. This version
sends the same commands in the same order, which the tests check against the robot's own logs. **This
version itself has not been run on a robot yet.** One known difference: the first move, to the start
position, now also sends PyLabRobot's default travel height.

## Tests

```bash
.venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest
```

## Licence

MIT, see [LICENSE](LICENSE).
