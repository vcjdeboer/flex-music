"""What the Flex motors sound like, and the limits the music stays within.

Measured on one Flex (robot software 8.8.1) with an 8-channel 50 uL pipette, 2026-12-17.
"""

# Pitch is proportional to speed: Hz per mm/s for each axis.
Z_HZ_PER_MM_S = 13.33
HZ_PER = {"x": 2.51, "y": 2.50, "z": Z_HZ_PER_MM_S}

# Opentrons default accelerations (mm/s^2). They are only used for the arithmetic, never changed.
Z_ACCEL = 150.0
ACC = {"x": 800.0, "y": 600.0, "z": Z_ACCEL}

# Time a queued command takes beyond its motion (s). Only valid for queued commands.
OVERHEAD = 0.16

# Limits. Speeds in mm/s, positions in mm in the deck frame.
Z_SPEED_MAX = 40.0
SPEED_CAP = {"x": 130.0, "y": 130.0, "z": Z_SPEED_MAX}
Z_MIN, Z_MAX, Z_START = 100.0, 170.0, 135.0
XMIN, XMAX, YMIN, YMAX = 64.0, 392.0, 80.0, 360.0
