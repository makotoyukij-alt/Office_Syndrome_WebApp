import unittest

import numpy as np

from Office_Syndrome_WebApp.posture_capture.person_counter import detect_people


class FixedDetector:
    def __init__(self, detections):
        self.detections = detections

    def detectMultiScale(self, image, **kwargs):
        return self.detections


class SequenceDetector:
    def __init__(self, detections):
        self.detections = iter(detections)

    def detectMultiScale(self, image, **kwargs):
        return next(self.detections)


class PersonCounterTests(unittest.TestCase):
    def test_counts_separate_faces_and_scales_boxes_to_original_frame(self):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frontal = FixedDetector([(20, 30, 40, 40), (150, 40, 30, 30)])
        profile = FixedDetector([])

        boxes = detect_people(frame, frontal, profile)

        self.assertEqual(len(boxes), 2)
        self.assertEqual(boxes[0], (64, 96, 128, 128))
        self.assertEqual(boxes[1], (480, 128, 96, 96))

    def test_merges_overlapping_face_candidates(self):
        frame = np.zeros((400, 400, 3), dtype=np.uint8)
        frontal = FixedDetector([(40, 40, 60, 60)])
        profile = SequenceDetector(
            [[(42, 42, 58, 58)], [(300, 42, 58, 58)]]
        )

        boxes = detect_people(frame, frontal, profile)

        self.assertEqual(len(boxes), 1)


if __name__ == "__main__":
    unittest.main()
