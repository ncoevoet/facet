"""Which faces decide a photo's eyes-open value, and the result of a photo without faces.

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
