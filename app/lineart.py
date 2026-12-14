"""Turn a generated drawing into a clean, print-ready Letter page."""

import numpy as np
from PIL import Image, PngImagePlugin
from scipy import ndimage

DPI = 300
LETTER = (2550, 3300)  # 8.5 x 11 in at 300 DPI
MARGIN = 150  # 0.5 in, which home printers can reach

THRESHOLD = 150  # darker than this becomes black; pale grays and tints become white
SPECK = 60  # black dots smaller than this many pixels (about 0.7 mm) are dropped


def ink_mask(gray, smallest):
    """True where there should be ink, ignoring dots smaller than `smallest` pixels."""
    ink = np.asarray(gray) < THRESHOLD
    labels, count = ndimage.label(ink, structure=np.ones((3, 3)))
    if count:
        big_enough = np.bincount(labels.ravel()) >= smallest
        big_enough[0] = False  # the paper
        ink = big_enough[labels]
    return ink


def make_page(picture):
    """Crop, enlarge and clean a drawing. Returns a black and white Letter page.

    The page is turned sideways when that lets the drawing print bigger.
    """
    gray = picture.convert("L")
    rows, cols = np.nonzero(ink_mask(gray, smallest=12))
    if not len(rows):
        raise ValueError("The drawing came out blank")
    gray = gray.crop((int(cols.min()), int(rows.min()), int(cols.max()) + 1, int(rows.max()) + 1))

    def fit(page):
        return min((page[0] - 2 * MARGIN) / gray.width, (page[1] - 2 * MARGIN) / gray.height)

    page_size = max(LETTER, LETTER[::-1], key=fit)
    scale = fit(page_size)
    size = (max(1, round(gray.width * scale)), max(1, round(gray.height * scale)))
    # Enlarging before going to pure black and white keeps the curves smooth.
    ink = ink_mask(gray.resize(size, Image.Resampling.LANCZOS), smallest=SPECK)

    page = Image.new("L", page_size, 255)
    drawing = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8))
    page.paste(drawing, ((page_size[0] - size[0]) // 2, (page_size[1] - size[1]) // 2))
    return page


def save_page(page, stem, title):
    """Write <stem>.pdf for printing and <stem>.png, which also holds the title, for the screen."""
    info = PngImagePlugin.PngInfo()
    info.add_itxt("Title", title)
    page.convert("1").save(stem.with_suffix(".pdf"), resolution=DPI)
    page.resize((page.width // 3, page.height // 3), Image.Resampling.LANCZOS).save(
        stem.with_suffix(".png"), pnginfo=info
    )
