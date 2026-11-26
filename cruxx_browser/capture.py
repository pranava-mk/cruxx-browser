"""Rules for saving a page as a picture or a PDF. PURE: no Gtk.

Upstream (Snap.swift) lets you drag an area, click an element or take the
whole page, then copies the picture and saves a PNG. This browser takes the
whole page, as a PNG or a PDF, and asks where to save it. The numbers and the
name follow Snap.swift.
"""

import os
import time

# The tallest picture, in pixels: past it a page that keeps loading has no end.
# Upstream: Snap.swift:78 (SnapGeometry.tallest).
TALLEST = 30000
# The most pixels a picture may have. Upstream: Snap.swift:80 (budget).
BUDGET = 64000000

KINDS = {"png": ".png", "pdf": ".pdf"}


def file_name(kind, when=None):
    """Return "Capture 2026-11-17 at 14.03.22.png" for KIND "png" or "pdf".

    A time, and not the site, which a private tab would give away in the
    Downloads folder. Upstream: Snap.swift:169 (fileName).
    """
    if kind not in KINDS:
        raise ValueError("unknown capture kind: %r" % (kind,))
    stamp = time.strftime("%Y-%m-%d at %H.%M.%S", when or time.localtime())
    return "Capture %s%s" % (stamp, KINDS[kind])


def with_extension(path, kind):
    """Return PATH with the extension of KIND, if it has none of its own."""
    if os.path.splitext(path)[1].lower() == KINDS[kind]:
        return path
    return path + KINDS[kind]


def fit(width, height):
    """Return the (width, height) of the picture to keep, cut at TALLEST and BUDGET.

    Upstream: Snap.swift:98-141 (plan, raster): a tall page is cut at the
    bottom, never scaled.
    """
    width, height = max(0, int(width)), max(0, int(height))
    if not width or not height:
        return 0, 0
    height = min(height, TALLEST, BUDGET // width)
    return width, height
