"""Lightweight face-based person counting for the camera preview."""

import os

import cv2


DETECTION_WIDTH = 400


def create_face_detectors():
    frontal_path = os.path.join(
        cv2.data.haarcascades, "haarcascade_frontalface_default.xml"
    )
    profile_path = os.path.join(
        cv2.data.haarcascades, "haarcascade_profileface.xml"
    )
    frontal_detector = cv2.CascadeClassifier(frontal_path)
    if frontal_detector.empty():
        raise RuntimeError(f"Unable to load OpenCV face detector: {frontal_path}")
    profile_detector = cv2.CascadeClassifier(profile_path)
    if profile_detector.empty():
        raise RuntimeError(f"Unable to load OpenCV profile face detector: {profile_path}")
    return frontal_detector, profile_detector


def detect_people(frame, frontal_detector, profile_detector):
    """Return face boxes; each non-overlapping box counts as one visible person."""
    height, width = frame.shape[:2]
    scale = min(1.0, DETECTION_WIDTH / width)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if scale < 1:
        scaled_width = max(1, round(width * scale))
        scaled_height = max(1, round(height * scale))
        gray = cv2.resize(
            gray, (scaled_width, scaled_height), interpolation=cv2.INTER_AREA
        )
    else:
        scaled_width = width
        scaled_height = height

    scale_x = width / scaled_width
    scale_y = height / scaled_height
    candidates = list(
        frontal_detector.detectMultiScale(
            gray,
            scaleFactor=1.2,
            minNeighbors=5,
            minSize=(20, 20),
        )
    )
    mirrored = cv2.flip(gray, 1)
    candidates.extend(
        profile_detector.detectMultiScale(
            gray,
            scaleFactor=1.2,
            minNeighbors=5,
            minSize=(20, 20),
        )
    )
    candidates.extend(
        (
            scaled_width - x - box_width,
            y,
            box_width,
            box_height,
        )
        for x, y, box_width, box_height in profile_detector.detectMultiScale(
            mirrored,
            scaleFactor=1.2,
            minNeighbors=5,
            minSize=(20, 20),
        )
    )

    unique_faces = []
    for candidate in sorted(candidates, key=lambda box: box[2] * box[3], reverse=True):
        x, y, box_width, box_height = candidate
        if any(
            _overlap_ratio(candidate, existing) > 0.5
            for existing in unique_faces
        ):
            continue
        unique_faces.append((x, y, box_width, box_height))

    return [
        (
            round(x * scale_x),
            round(y * scale_y),
            round(box_width * scale_x),
            round(box_height * scale_y),
        )
        for x, y, box_width, box_height in unique_faces
    ]


def _overlap_ratio(first, second):
    x, y, width, height = first
    other_x, other_y, other_width, other_height = second
    intersection_width = max(
        0, min(x + width, other_x + other_width) - max(x, other_x)
    )
    intersection_height = max(
        0, min(y + height, other_y + other_height) - max(y, other_y)
    )
    intersection = intersection_width * intersection_height
    return intersection / min(width * height, other_width * other_height)


def draw_people(frame, faces):
    height, width = frame.shape[:2]
    for x, y, box_width, box_height in faces:
        cv2.rectangle(
            frame,
            (max(0, x), max(0, y)),
            (min(width - 1, x + box_width), min(height - 1, y + box_height)),
            (0, 220, 0),
            2,
            cv2.LINE_AA,
        )

    label = f"People: {len(faces)}"
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.7
    padding = 10
    (text_width, text_height), _ = cv2.getTextSize(label, font, scale, 2)
    x = max(8, width - text_width - padding * 2 - 8)
    y = 12
    cv2.rectangle(
        frame,
        (x, y),
        (x + text_width + padding * 2, y + text_height + padding * 2),
        (15, 15, 15),
        -1,
    )
    cv2.putText(
        frame,
        label,
        (x + padding, y + text_height + padding),
        font,
        scale,
        (0, 220, 0),
        2,
        cv2.LINE_AA,
    )
