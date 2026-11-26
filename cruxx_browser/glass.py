"""The noise tile (grain) for the wash of a space. Cairo only.

The window is always opaque. The Glass setting is gone. This module keeps
only the grain tile that the space gradients use.
"""

import os
import random
import re
import tempfile

TILE = 96
GRAIN_STEPS = 10
_SAFE_URI = re.compile(r"file://[A-Za-z0-9/._%~+-]+")


def safe_uri(uri):
    """Return URI if CSS may use it in url(), else None."""
    return uri if isinstance(uri, str) and _SAFE_URI.fullmatch(uri) else None


def grain_path(cache_dir, step):
    return os.path.join(cache_dir, "grain-%d.png" % step)


def make_grain(cache_dir, step):
    """Write the noise tile for STEP (1 to GRAIN_STEPS) once. Return its path, or None.

    The tile is white and black noise. Its strength follows STEP. The same
    file serves every start, so nothing is drawn again.
    """
    if not 1 <= step <= GRAIN_STEPS:
        return None
    path = grain_path(cache_dir, step)
    if os.path.isfile(path):
        return path
    try:
        import cairo
        os.makedirs(cache_dir, mode=0o700, exist_ok=True)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, TILE, TILE)
        data = surface.get_data()
        rng = random.Random(7)
        top = int(8 + 40 * step / GRAIN_STEPS)
        for i in range(0, TILE * TILE * 4, 4):
            level = rng.randrange(256)
            alpha = rng.randrange(top)
            # Premultiplied BGRA.
            value = level * alpha // 255
            data[i:i + 4] = bytes((value, value, value, alpha))
        surface.mark_dirty()
        fd, temp = tempfile.mkstemp(dir=cache_dir, suffix=".png")
        os.close(fd)
        surface.write_to_png(temp)
        os.chmod(temp, 0o600)
        os.replace(temp, path)
        return path
    except (OSError, ImportError, ValueError):
        return None
