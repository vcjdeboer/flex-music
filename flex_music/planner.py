"""Turn a take into robot moves.

A note is one straight move: its speed sets the pitch and its distance sets the length.
Melody notes move Z only. A chord moves two or three axes at once, one pitch per axis.
Everything has to stay inside the Z window and the deck area, so two small searches
choose which way each move goes: `plan_z` for the melody, `place_moves` for the chords.
"""

import itertools
import math
import sys

from . import motors, songs
from .motors import ACC, HZ_PER, SPEED_CAP, XMAX, XMIN, YMAX, YMIN

R = 190.0                                      # new key root C'
NEW = lambda semis: R * 2 ** (semis / 12)      # noqa: E731
CHORDS = {   # name: ({axis: Hz}, seconds). plan() picks the length of the final I
    "V7 (B-flat over E)": ({"y": NEW(5), "x": NEW(-1)}, 1.2),    # F' 253.6 over B'3 179.3 = old B-flat/E
    "I  (A over F)":      ({"y": NEW(4), "x": NEW(0)}, 2.0),     # E' 239.4 over C' 190  = old A/F (tested)
    "turn V7 (F over B)": ({"y": NEW(5), "x": NEW(-1)}, 1.2),    # same sound as the modulation V7
    "turn IV (A over F)": ({"y": NEW(9), "x": NEW(5)}, 1.2),     # A' 319.5 over F' 253.6
    "turn I (E over C)":  ({"y": NEW(4), "x": NEW(0)}, 2.0),     # the tested chord
    "cool chord (E over C)": ({"y": NEW(4), "x": NEW(0)}, 2.0),  # the tested chord
    "final I (E over C)": ({"y": NEW(4), "x": NEW(0)}, 2.0),     # medley ending: same chord, held longer
    # Silent Night ending of the 16:23 run (NOT the loud 16:27 one): original triad voicing
    "triad C-E-G (16:23)": ({"z": NEW(0), "x": NEW(4), "y": NEW(7)}, 2.0),
}
TRANSITIONS = {"2": ["turn V7 (F over B)", "turn I (E over C)"],
               "4": ["turn IV (A over F)", "turn V7 (F over B)", "turn I (E over C)"]}

# medley: Jingle Bells, We Wish You a Merry Christmas, O Christmas Tree. silent: Silent Night.
TAKES = {"medley": ["1", "2", "4"], "silent": ["6"]}
TAKE = "medley"
START = {"medley": (64.0, 80.0), "silent": (253.4, 329.3)}   # x, y of the take's first note
# Fixed directions for the Silent Night ending
FORCED_SIGNS = {"silent": {"cool chord (E over C)": {"x": 1, "y": -1},
                           "triad C-E-G (16:23)": {"x": -1, "y": 1}}}
FINAL_I_WALLS = (3.0, 2.8, 2.6, 2.4, 2.2, 2.0)   # longest that fits; voices/speeds unchanged


def song_settings(name):
    """-> (root Hz, quarter note in s, minimum time at pitch in s)."""
    if name.startswith("1 "):
        return 285.0 / 2, 0.62, 0.25
    return 190.0, 0.80, 0.12


def note_moves(hz, seconds, plateau):
    """-> (v, wall, min_parts)."""
    v = round(hz / motors.Z_HZ_PER_MM_S, 2)
    assert v <= motors.Z_SPEED_MAX + 1e-9, (hz, v)
    min_wall = motors.OVERHEAD + 2 * v / motors.Z_ACCEL + plateau
    wall = max(seconds, min_wall)
    parts = 1
    while v * (wall / parts - motors.OVERHEAD - v / motors.Z_ACCEL) > (motors.Z_MAX - motors.Z_MIN) and parts < 6:
        parts += 1
    return v, wall, parts, min_wall


def plan_z(prog):
    """DP over the notes of the whole program; returns (z0, [planned items])."""
    notes = [(k, it) for k, it in enumerate(prog) if it[0] == "note"]
    shapes = [note_moves(it[2], it[3], it[4]) for _, it in notes]
    sys.setrecursionlimit(20000)
    memo = {}

    def best(i, z):
        if i == len(notes):
            return (0, []) if z >= motors.Z_MIN - 1e-6 else (math.inf, None)
        key = (i, round(z, 1))
        if key in memo:
            return memo[key]
        v, wall, min_parts, min_wall = shapes[i]
        result = (math.inf, None)
        for parts in range(min_parts, min_parts + 3):
            if wall / parts < min_wall - 1e-9:
                break
            d = v * (wall / parts - motors.OVERHEAD - v / motors.Z_ACCEL)
            if d <= 0:
                break
            for dirs in itertools.product((-1, 1), repeat=parts):
                zs, zz = [], z
                for sgn in dirs:
                    zz += sgn * d
                    if not (motors.Z_MIN - 1e-6 <= zz <= motors.Z_MAX + 1e-6):
                        break
                    zs.append(zz)
                else:
                    cost, rest = best(i + 1, zz)
                    cost += parts - 1
                    if cost < result[0]:
                        result = (cost, [zs] + rest)
            if result[0] == 0:
                break
        memo[key] = result
        return result

    cands = sorted((motors.Z_MIN + k / 10 for k in range(int((motors.Z_MAX - motors.Z_MIN) * 10) + 1)),
                   key=lambda z: abs(z - motors.Z_START))
    top = min(((best(0, z0)[0], abs(z0 - motors.Z_START), z0) for z0 in cands[::5]), key=lambda t: t[:2])
    cost, _, z0 = top
    choice = best(0, z0)[1]
    if choice is None:
        raise ValueError("program does not fit the Z window")
    planned, j = [], 0
    for it in prog:
        if it[0] != "note":
            planned.append(it)
            continue
        v, wall, _, min_wall = shapes[j]
        zs = choice[j]
        stretched = it[3] < min_wall - 1e-9
        for p, z in enumerate(zs):
            planned.append(("z", it[1] + (" (stretched)" if stretched else "")
                            + (f" part {p + 1}/{len(zs)}" if len(zs) > 1 else ""),
                            round(z, 2), v, wall / len(zs)))
        j += 1
    return z0, cost, planned


def move_shape(voices, wall):
    """-> dict axis: speed (mm/s), path speed V, path accel a, distance D per axis."""
    v = {ax: hz / HZ_PER[ax] for ax, hz in voices.items()}
    for ax, s in v.items():
        assert s <= SPEED_CAP[ax] + 1e-9, (ax, s)
    V = math.sqrt(sum(s * s for s in v.values()))
    a = min(ACC[ax] / (s / V) for ax, s in v.items())
    D = V * (wall - motors.OVERHEAD - V / a)
    assert D > 0, voices
    return v, V, a, {ax: D * s / V for ax, s in v.items()}


def build_program():
    by_number = {name.split()[0]: (name, melody) for name, _, melody in songs.SONGS}
    prog = [("lights", True)]
    order = TAKES[TAKE]
    for k, num in enumerate(order):
        name, melody = by_number[num]
        root, beat, plateau = song_settings(name)
        hz = {n: root * 2 ** (s / 12) for n, s in songs.SEMITONES.items()}
        short = name.split(" ", 1)[1]
        for i, (n, b) in enumerate(melody):
            prog.append(("note", f"{short} {i + 1:02d} {n} {b}b", hz[n], b * beat, plateau))
        if num == "1":
            prog += [("move", "V7 (B-flat over E)"), ("move", "I  (A over F)")]
        elif k == len(order) - 1 and TAKE == "silent":
            prog += [("move", "cool chord (E over C)"), ("move", "triad C-E-G (16:23)")]
        elif k == len(order) - 1:
            prog += [("move", "turn IV (A over F)"), ("move", "turn V7 (F over B)"),
                     ("move", "final I (E over C)")]
        else:
            prog += [("move", m) for m in TRANSITIONS[num]]
    prog.append(("lights", False))
    return prog


def place_moves(planned, z0):
    """Pick signs for every chord/triad move (depth-first) so X, Y and Z stay in bounds.
    Songs play where the previous move ended. Prefers staying near the front."""
    moves = [it for it in planned if it[0] == "move"]
    shapes = [move_shape(*CHORDS[m[1]]) for m in moves]
    z_at, z = [], z0
    for it in planned:
        if it[0] == "z":
            z = it[2]
        elif it[0] == "move":
            z_at.append(z)
    dead = set()

    def dfs(k, x, y):
        if k == len(moves):
            return []
        key = (k, round(x), round(y))
        if key in dead:
            return None
        v, V, a, d = shapes[k]
        axes = sorted(d)
        opts = []
        for sg in itertools.product((1, -1), repeat=len(axes)):
            dd = dict(zip(axes, sg))
            want = FORCED_SIGNS.get(TAKE, {}).get(moves[k][1], {})
            if any(dd.get(ax) != sgn for ax, sgn in want.items()):
                continue
            nx = x + dd.get("x", 1) * d.get("x", 0)
            ny = y + dd.get("y", 1) * d.get("y", 0)
            nz = z_at[k] + dd.get("z", 1) * d.get("z", 0)
            if XMIN <= nx <= XMAX and YMIN <= ny <= YMAX and motors.Z_MIN <= nz <= motors.Z_MAX:
                opts.append((ny, nx, nz))
        for ny, nx, nz in sorted(opts):          # front first
            rest = dfs(k + 1, nx, ny)
            if rest is not None:
                return [(nx, ny, nz)] + rest
        dead.add(key)
        return None

    path = dfs(0, *START[TAKE])
    if path is None:
        raise ValueError("no direction choice keeps every chord on the deck")
    out, k, pos = [], 0, START[TAKE]
    for it in planned:
        if it[0] == "z":
            out.append(it + (pos,))
        elif it[0] == "move":
            v, V, a, d = shapes[k]
            x, y, zn = path[k]
            out.append(("move", it[1], round(x, 2), round(y, 2), round(zn, 2), round(V, 2),
                        CHORDS[it[1]][1], v, a))
            pos = (x, y)
            k += 1
        else:
            out.append(it)
    return out


def plan(take):
    """-> (start z, extra note splits, items) for one take."""
    global TAKE
    TAKE = take
    prog = build_program()
    z0, cost, planned = plan_z(prog)
    best = None
    if TAKE == "medley":
        for fw in FINAL_I_WALLS:
            CHORDS["final I (E over C)"] = (CHORDS["final I (E over C)"][0], fw)
            try:
                return z0, cost, place_moves(planned, z0)
            except (ValueError, AssertionError):
                continue
        raise ValueError("the final chord does not fit the deck")
    for tw in (2.0,):                                   # the 16:23 lengths, unchanged
        for cw in (2.0,):
            CHORDS["triad C-E-G (16:23)"] = (CHORDS["triad C-E-G (16:23)"][0], tw)
            CHORDS["cool chord (E over C)"] = (CHORDS["cool chord (E over C)"][0], cw)
            try:
                best = place_moves(planned, z0)
                break
            except (ValueError, AssertionError):
                continue
        if best is not None:
            break
    if best is None:
        raise ValueError("the ending does not fit the deck")
    return z0, cost, best
