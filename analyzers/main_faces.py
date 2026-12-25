"""Which faces decide a photo's eyes-open value, the frame share of faces, and the results without a usable face.

A passer-by in the background must not decide which frame of a burst is the best one, so
only the *main* faces count: those at least ``MAIN_FACE_MIN_HEIGHT`` times as tall as the
tallest one. Both face analyzers and ``Facet.recompute_eyes_expression`` ask here.
"""

MAIN_FACE_MIN_HEIGHT = 0.8


def main_faces_eyes_open(faces):
    """Lowest eyes-open score of the main faces, None when none of them has a score.

    ``faces`` holds one ``(height, eyes_open_score)`` pair for each detected face.
    """
    tallest = max((height for height, _ in faces), default=0)
    return min((eyes for height, eyes in faces
                if eyes is not None and height >= MAIN_FACE_MIN_HEIGHT * tallest), default=None)


def face_details_eyes_open(face_details):
    """:func:`main_faces_eyes_open` of the ``face_details`` of a scan result."""
    return main_faces_eyes_open([(face['bbox'][3] - face['bbox'][1], face['eyes_open_score'])
                                 for face in face_details])


def no_faces_result(max_confidence=0):
    """What ``analyze_faces`` answers for a photo in which it found no usable face."""
    return {
        'face_count': 0, 'face_quality': 0, 'eye_sharpness': 0,
        'is_blink': 0, 'eyes_open_score': None, 'face_area': 0, 'bbox': None,
        'face_sharpness': 0, 'raw_eye_sharpness': 0,
        'is_group_portrait': 0, 'max_face_confidence': max_confidence,
        'face_details': []
    }


def unknown_faces_result():
    """Faces UNKNOWN (not absent): every value is NULL, never a measured zero.

    ``face_details`` None tells the save to keep the stored faces (an empty list
    would delete them); the count and the per-face metrics are None so the scorer
    reads them as neutral instead of "no face / no face quality / not blinking".
    """
    return dict.fromkeys(no_faces_result())


def area_in_frame(bbox, width, height):
    """The area of a face box ``(x1, y1, x2, y2)`` without the part outside the frame."""
    x1, y1, x2, y2 = bbox
    return max(0, min(x2, width) - max(x1, 0)) * max(0, min(y2, height) - max(y1, 0))


def face_frame_ratio(face_res, width, height):
    """The share of the frame the faces of an ``analyze_faces`` result cover, None when they are unknown.

    At most 1: where faces overlap, that part counts for each of them, and the database refuses a larger share.
    """
    area = face_res.get('face_area', 0)
    return None if area is None else min(1.0, area / (width * height))
