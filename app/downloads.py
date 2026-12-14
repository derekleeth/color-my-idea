"""Make full-size PNG and SVG files from a page's PDF."""

import io
import re
import struct

import numpy as np
from PIL import Image
from scipy import ndimage

from lineart import DPI

TOLERANCE = 0.6  # how far, in pixels (1/300 inch), traced lines may stray


def read_page(pdf):
    """The black and white drawing inside a PDF made by lineart.save_page, at full size."""
    data = pdf.read_bytes()
    start = data.index(b"/Subtype /Image")
    head_end = data.index(b"stream", start)
    head = data[start:head_end]
    width, height, length = (int(re.search(rb"/%s (\d+)" % key, head)[1]) for key in (b"Width", b"Height", b"Length"))
    if b"/CCITTFaxDecode" not in head:
        raise ValueError("Not a page made by this app")
    begin = head_end + len(b"stream")
    begin += 2 if data[begin : begin + 2] == b"\r\n" else 1
    fax = data[begin : begin + length]
    # The drawing is stored as fax data, which Pillow can open once it has a TIFF header.
    tags = [
        (256, 4, width), (257, 4, height), (258, 3, 1), (259, 3, 4), (262, 3, 1),
        (273, 4, 8 + 2 + 8 * 12 + 4), (278, 4, height), (279, 4, length),
    ]  # fmt: skip
    header = struct.pack("<2sHLH", b"II", 42, 8, len(tags))
    header += b"".join(struct.pack("<HHLL", tag, kind, 1, value) for tag, kind, value in tags) + bytes(4)
    with Image.open(io.BytesIO(header + fax)) as picture:
        return picture.convert("1")


def to_png(page):
    out = io.BytesIO()
    page.save(out, "PNG", dpi=(DPI, DPI), optimize=True)
    return out.getvalue()


def outlines(ink):
    """Trace the edge of every inked area. Returns closed loops of (x, y) points."""
    field = ndimage.gaussian_filter(np.pad(ink, 2).astype(np.float32), 0.8)
    inside = field > 0.5
    width = field.shape[1]
    # Look at each square of four neighbouring pixels, going clockwise from the top left.
    corners = [inside[:-1, :-1], inside[:-1, 1:], inside[1:, 1:], inside[1:, :-1]]
    rows, cols = np.nonzero(np.logical_or.reduce(corners) & ~np.logical_and.reduce(corners))
    corner = [c[rows, cols] for c in corners]
    cell = rows * width + cols
    # Each side of the square has a number: even for horizontal sides, odd for vertical ones.
    side = np.stack([2 * cell, 2 * (cell + 1) + 1, 2 * (cell + width), 2 * cell + 1])

    starts, ends = [], []
    for k in range(4):
        a, b, c, d = (corner[(k + step) % 4] for step in range(4))
        enters = np.nonzero(~a & b)[0]  # the edge comes in here, and leaves where the ink stops
        leaves = np.where(~c[enters], k + 1, np.where(~d[enters], k + 2, k + 3)) % 4
        starts.append(side[k, enters])
        ends.append(side[leaves, enters])
    starts, ends = np.concatenate(starts), np.concatenate(ends)
    if not len(starts):
        return []
    order = np.argsort(starts)
    starts, ends = starts[order], ends[order]
    following = np.searchsorted(starts, ends).tolist()

    # Where along each side the edge crosses, and so its exact position.
    first = starts // 2
    second = first + np.where(starts % 2, width, 1)
    flat = field.ravel()
    along = (0.5 - flat[first]) / (flat[second] - flat[first])
    y, x = np.divmod(first, width)
    points = np.stack([x + np.where(starts % 2, 0, along), y + np.where(starts % 2, along, 0)], axis=1) - 1.5

    loops, seen = [], bytearray(len(following))
    for start in range(len(following)):
        loop, at = [], start
        while not seen[at]:
            seen[at] = 1
            loop.append(at)
            at = following[at]
        if len(loop) > 3:
            loops.append(points[loop])
    return loops


def simplify(points):
    """Keep only the points a closed loop needs to stay within TOLERANCE."""
    far = int(np.argmax(((points - points[0]) ** 2).sum(axis=1)))
    ring = np.vstack([points, points[:1]])
    keep, todo = {0, far}, [(0, far), (far, len(points))]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        line, rest = ring[b] - ring[a], ring[a + 1 : b] - ring[a]
        length = np.hypot(*line)
        if length:
            gaps = np.abs(line[0] * rest[:, 1] - line[1] * rest[:, 0]) / length
        else:
            gaps = np.hypot(rest[:, 0], rest[:, 1])
        worst = int(np.argmax(gaps))
        if gaps[worst] > TOLERANCE:
            middle = a + 1 + worst
            keep.add(middle)
            todo += [(a, middle), (middle, b)]
    return ring[sorted(keep)]


def curve(points):
    """SVG path commands for a closed loop, with each bend rounded by at most about a pixel."""
    ahead = np.roll(points, -1, axis=0) - points
    length = np.maximum(np.hypot(ahead[:, 0], ahead[:, 1]), 1e-6)
    out = ahead / length[:, None]
    into = np.roll(out, 1, axis=0)
    bend = np.hypot(*(out - into).T) / 2  # sine of half the turn
    reach = np.minimum(2 / np.maximum(bend, 1e-6), np.minimum(length, np.roll(length, 1)) / 2)[:, None]
    before, after = points - reach * into, points + reach * out
    parts = [
        f"L{a:.1f} {b:.1f}Q{c:.1f} {d:.1f} {e:.1f} {f:.1f}"
        for a, b, c, d, e, f in np.hstack([before, points, after]).tolist()
    ]
    return "M" + parts[0][1:] + "".join(parts[1:]) + "Z"


def to_svg(page, title):
    """Trace the drawing into real vector shapes, on a see-through background."""
    paths = [curve(simplify(loop)) for loop in outlines(~np.asarray(page))]
    title = title.replace("&", "&amp;").replace("<", "&lt;")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{page.width / DPI}in" height="{page.height / DPI}in" '
        f'viewBox="0 0 {page.width} {page.height}"><title>{title}</title>'
        f'<path fill-rule="evenodd" d="{"".join(paths)}"/></svg>\n'
    ).encode()
