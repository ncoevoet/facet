"""The picture a second face search looks at, for a photo in which the first search found no face.

A detector misses a face that fills the frame: it is larger than any face the detector was
trained on. The whole photo made small, in the middle of a black square, brings such a face
back to a size it knows. Both face analyzers use this, and only for a photo left without a
face, so a photo with a face keeps exactly what the first search found.
"""

import cv2
import numpy as np

CLOSE_UP_CANVAS = 256       # side of the black square
# On a graphics card the square has the size of the normal search. There, any other size costs
# about 60 ms for each change of size, twice per photo; the two squares find the same faces.
CLOSE_UP_CANVAS_CUDA = 640
_PICTURE_SIDE = 160         # long side of the photo on it
_FIRST_SIDE = 640           # an exact shrink from full size would take longer than the search


def close_up_canvas(img, side=CLOSE_UP_CANVAS):
    """``(canvas, offset, scale)`` of a photo; a canvas point is ``(point - offset) * scale`` in the photo."""
    h, w = img.shape[:2]
    small = img
    if max(h, w) > _FIRST_SIDE:
        small = cv2.resize(img, _fit(w, h, _FIRST_SIDE))
    width, height = _fit(w, h, _PICTURE_SIDE)
    small = cv2.resize(small, (width, height), interpolation=cv2.INTER_AREA)
    x, y = (side - width) // 2, (side - height) // 2
    canvas = np.zeros((side, side, 3), dtype=np.uint8)
    canvas[y:y + height, x:x + width] = small
    return canvas, np.array([x, y], dtype=np.float32), np.array([w / width, h / height], dtype=np.float32)


def _fit(w, h, side):
    ratio = side / max(h, w)
    return max(1, round(w * ratio)), max(1, round(h * ratio))
