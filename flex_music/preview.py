"""Preview a take as a WAV file, without a robot.

A model of the measured sound, good for judging tempo, key and recognisability, not timbre.
"""

import math
import wave

import numpy as np

from . import motors
from .motors import HZ_PER
from .planner import START

SR = 44100
LEAD = 0.10          # silent part of the overhead before motion
HARM_DB = [0, -4, -10, -2, -15, -10, -22, -6]   # base harmonic levels
DRONE = [(285.0, -8.0), (755.0, -6.0), (848.0, -4.0)]   # (Hz, dB re note peak)


def formant_db(f):
    """Body resonance: boost near 1.6 kHz, gentle roll-off above 4 kHz."""
    return 12.0 * math.exp(-((f - 1600.0) / 450.0) ** 2) - max(0.0, (f - 4000.0) / 400.0)


def speed_profile(d, v, a, dt):
    """Trapezoid (or triangle) speed samples for distance d, cruise v, accel a."""
    if d >= v * v / a:
        ta, tc = v / a, d / v - v / a
        vp = v
    else:
        ta, tc = math.sqrt(d / a), 0.0
        vp = a * ta
    t = np.arange(0, 2 * ta + tc, dt)
    return np.where(t < ta, a * t, np.where(t < ta + tc, vp, np.maximum(0.0, vp - a * (t - ta - tc))))


def render(z0, moves, drone=True):
    out, z = [], z0
    phase = np.zeros(8)
    dphase = np.zeros(len(DRONE))
    for tag, z_new, v, wall in moves:
        d = abs(z_new - z)
        z = z_new
        prof = speed_profile(d, v, motors.Z_ACCEL, 1 / SR)
        motion = len(prof) / SR
        lead = np.zeros(int(LEAD * SR))
        tail = np.zeros(max(0, int((wall - motion - LEAD) * SR)))
        f0 = motors.Z_HZ_PER_MM_S * prof
        env = (prof / v) ** 0.7
        note = np.zeros_like(prof)
        for h in range(1, 9):
            fh = f0 * h
            gain = 10 ** ((HARM_DB[h - 1] + formant_db(h * motors.Z_HZ_PER_MM_S * v)) / 20)
            ph = phase[h - 1] + 2 * np.pi * np.cumsum(fh) / SR
            phase[h - 1] = ph[-1] if len(ph) else phase[h - 1]
            note += gain * np.sin(ph) * (fh < SR / 2 - 1000)
        note *= env
        if drone:
            for k, (fd, db) in enumerate(DRONE):
                ph = dphase[k] + 2 * np.pi * fd * np.arange(1, len(prof) + 1) / SR
                dphase[k] = ph[-1]
                note += 10 ** (db / 20) * 3.0 * np.sin(ph) * env
        note += 0.02 * np.random.default_rng(len(out)).standard_normal(len(prof)) * env   # step noise
        out += [lead, note, tail]
    return np.concatenate(out)


def write_wav(path, y):
    y = y / (np.abs(y).max() + 1e-9) * 0.8
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((y * 32767).astype("<i2").tobytes())


def render_take(take, z0, items, path):
    out, z, pos = [], z0, (START[take][0], START[take][1], z0)
    for it in items:
        if it[0] == "z":
            out.append(render(z, [it[1:5]], drone=True))
            z = it[2]
            pos = (it[5][0], it[5][1], z)
        elif it[0] == "rest":
            out.append(np.zeros(int(it[1] * SR)))
        elif it[0] == "move":
            _, _, x, y, zn, V, wall, v, a = it
            D = math.dist(pos, (x, y, zn))
            pos, z = (x, y, zn), zn
            prof = speed_profile(D, V, a, 1 / SR)
            env = (prof / V) ** 0.7
            tone = np.zeros_like(prof)
            for ax, s in v.items():
                f0 = HZ_PER[ax] * s * prof / V
                for h in range(1, 9):
                    g = 10 ** ((HARM_DB[h - 1] + formant_db(h * HZ_PER[ax] * s)) / 20)
                    tone += g * np.sin(2 * np.pi * np.cumsum(f0 * h) / SR)
            out += [np.zeros(int(LEAD * SR)), tone * env,
                    np.zeros(max(0, int((wall - len(prof) / SR - LEAD) * SR)))]
    y_all = np.concatenate(out)
    write_wav(path, y_all)
    print(f"preview: {path}  ({len(y_all) / SR:.1f} s)")
