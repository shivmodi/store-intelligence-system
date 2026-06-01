"""YOLOv8 person detector wrapper.

The ultralytics import is lazy so that the service can run in `synthetic`
mode (which produces its own detections) on machines that do not have the
heavy ML dependencies installed.
"""
import logging
from typing import List, Tuple

import numpy as np

import config

logger = logging.getLogger("ai.detector")

# A detection is (x1, y1, x2, y2, confidence).
Detection = Tuple[int, int, int, int, float]


class PersonDetector:
    """Detects people in a frame using a pre-trained YOLOv8 model."""

    def __init__(self) -> None:
        self.model = None
        self._load()

    def _load(self) -> None:
        try:
            from ultralytics import YOLO  # heavy import, done lazily
        except ImportError as exc:  # pragma: no cover - depends on env
            logger.warning(
                "ultralytics not available (%s). Detector disabled; "
                "use VIDEO_SOURCE=synthetic for a dependency-free demo.", exc
            )
            return

        try:
            logger.info("Loading YOLO model '%s' on device '%s'...",
                        config.YOLO_MODEL, config.YOLO_DEVICE)
            self.model = YOLO(config.YOLO_MODEL)
            logger.info("YOLO model loaded.")
        except Exception as exc:  # pragma: no cover - model download issues
            logger.error("Failed to load YOLO model: %s", exc)
            self.model = None

    @property
    def available(self) -> bool:
        return self.model is not None

    def detect(self, frame: np.ndarray) -> List[Detection]:
        """Return a list of person bounding boxes for the given frame."""
        if self.model is None:
            return []

        try:
            results = self.model.predict(
                frame,
                conf=config.YOLO_CONF,
                classes=[config.PERSON_CLASS_ID],
                device=config.YOLO_DEVICE,
                verbose=False,
            )
        except Exception as exc:  # pragma: no cover - inference robustness
            logger.error("YOLO inference failed: %s", exc)
            return []

        detections: List[Detection] = []
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            for box in boxes:
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                conf = float(box.conf[0])
                detections.append((int(x1), int(y1), int(x2), int(y2), conf))
        return detections
