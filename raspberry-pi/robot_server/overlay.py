"""Draws detections onto frames for the video sent to the app."""

from __future__ import annotations

from typing import Optional

from .detector import DetectionResult

# BGR colours per category
COLORS = {
    "pest": (0, 140, 255),      # orange
    "disease": (60, 60, 235),   # red
    "healthy": (90, 200, 60),   # green
    "other": (230, 200, 40),    # cyan-ish
}


def draw(image, result: Optional[DetectionResult]):
    """Return a copy of `image` with boxes / labels. Never mutates the input."""
    import cv2

    out = image.copy()
    if result is None or not result.items:
        return out
    h, w = out.shape[:2]
    classify_rows = 0
    for det in result.items:
        color = COLORS.get(det.category, COLORS["other"])
        text = f"{det.label} {det.score * 100:.0f}%"
        if det.box is not None:
            x1, y1, x2, y2 = (int(det.box[0] * w), int(det.box[1] * h),
                              int(det.box[2] * w), int(det.box[3] * h))
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
            anchor = (x1, max(16, y1 - 6))
        else:
            # classifier result: stack labels in the top-left corner
            anchor = (10, 28 + classify_rows * 26)
            classify_rows += 1
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        cv2.rectangle(out, (anchor[0] - 2, anchor[1] - th - 6),
                      (anchor[0] + tw + 4, anchor[1] + 4), color, -1)
        cv2.putText(out, text, anchor, cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (255, 255, 255), 1, cv2.LINE_AA)
    return out
