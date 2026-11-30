"""Business logic: decode images, run analysis, serialize results."""

from __future__ import annotations

import base64
import tempfile
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np

from technique_titan.analysis import (
    AnalysisResult,
    analyze_hands,
    draw_all_overlays,
    score_detected_hands,
)
from technique_titan.coaching import annotate_with_coaching, generate_coaching

from .analyze_coach_plan import coach_plan_for_photo_hands, coach_plan_for_video
from technique_titan.detection import HandDetection, HandDetector

from technique_titan.progress.reducer import draft_from_analyze_hands, draft_from_video_frames

from .progress_helpers import draft_to_out, min_confidence, scoring_version
from .scorer import apply_scorer
from .schemas import (
    AnalyzeCoachPlanOut,
    AnalyzeResponse,
    CoachingOut,
    CoachingTipOut,
    HandResultOut,
    LandmarkHandIn,
    SessionDraftOut,
    VideoAnalyzeResponse,
    VideoFrameScore,
)


def decode_image_bytes(data: bytes) -> np.ndarray:
    arr = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Could not decode image bytes")
    return image


def encode_png_base64(image_bgr: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", image_bgr)
    if not ok:
        raise ValueError("Could not encode overlay PNG")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _coaching_out(
    result: AnalysisResult, scoring_config: dict, coaching_config: dict
) -> CoachingOut:
    report = generate_coaching(
        result.scores,
        result.severities,
        result.criterion_metrics,
        scoring_config,
        coaching_config,
    )

    def tip_out(tip) -> CoachingTipOut:
        return CoachingTipOut(
            criterion=tip.criterion,
            severity=tip.severity,
            direction=tip.direction,
            problem=tip.problem,
            fix=tip.fix,
            priority=tip.priority,
        )

    return CoachingOut(
        tips=[tip_out(t) for t in report.tips],
        primary=tip_out(report.primary) if report.primary else None,
        encouragement=report.encouragement,
    )


def serialize_hand(
    result: AnalysisResult, scoring_config: dict, coaching_config: dict
) -> HandResultOut:
    metrics = {
        k: (None if v is None or (isinstance(v, float) and np.isnan(v)) else float(v))
        for k, v in result.criterion_metrics.items()
    }
    return HandResultOut(
        label=result.label,
        handedness=result.hand.handedness,
        confidence=float(result.hand.confidence),
        scores=result.scores,
        severities=result.severities,
        composite_score=result.composite_score,
        composite_severity=result.composite_severity,
        criterion_metrics=metrics,
        coaching=_coaching_out(result, scoring_config, coaching_config),
        landmarks=result.hand.landmarks.round(6).tolist(),
    )


def _photo_progress_draft(
    hands: List[HandResultOut], scoring_config: dict
) -> SessionDraftOut | None:
    if not hands:
        return None
    try:
        draft = draft_from_analyze_hands(
            [h.model_dump() for h in hands],
            source="photo",
            min_confidence=min_confidence(scoring_config),
            duration_s=0.0,
            frames_seen=1,
        )
    except ValueError:
        return None
    if not draft.hands:
        return None
    return draft_to_out(draft, scoring_config)


def analyze_image_bgr(
    image_bgr: np.ndarray,
    detector: HandDetector,
    scoring_config: dict,
    coaching_config: dict,
    *,
    include_overlay: bool = True,
) -> AnalyzeResponse:
    results = apply_scorer(analyze_hands(image_bgr, detector, scoring_config))
    if not results:
        return AnalyzeResponse(
            hands=[],
            overlay_png_base64=(
                encode_png_base64(image_bgr) if include_overlay else None
            ),
            message="No hand detected. Try a clearer, well-lit image with the hand fully visible.",
        )

    overlay_b64 = None
    if include_overlay:
        annotated = annotate_with_coaching(
            image_bgr, results, scoring_config, coaching_config, draw_all_overlays
        )
        overlay_b64 = encode_png_base64(annotated)

    hands_out = [serialize_hand(r, scoring_config, coaching_config) for r in results]
    coach_raw = coach_plan_for_photo_hands(hands_out, scoring_config, coaching_config)
    coach_plan = AnalyzeCoachPlanOut(**coach_raw) if coach_raw else None
    return AnalyzeResponse(
        scoring_version=scoring_version(scoring_config),
        hands=hands_out,
        overlay_png_base64=overlay_b64,
        progress_draft=_photo_progress_draft(hands_out, scoring_config),
        coach_plan=coach_plan,
    )


def landmark_hand_to_detection(hand: LandmarkHandIn) -> HandDetection:
    landmarks = np.asarray(hand.landmarks, dtype=float)
    if landmarks.shape != (21, 3):
        raise ValueError("Each hand must provide landmarks with shape (21, 3)")
    world = None
    if hand.world_landmarks is not None:
        world = np.asarray(hand.world_landmarks, dtype=float)
        if world.shape != (21, 3):
            raise ValueError("world_landmarks must have shape (21, 3)")
    return HandDetection(
        landmarks=landmarks,
        world_landmarks=world,
        handedness=hand.handedness,
        confidence=float(hand.confidence),
    )


def score_landmark_hands(
    hands_in: List[LandmarkHandIn],
    scoring_config: dict,
    coaching_config: dict,
    *,
    include_overlay: bool = False,
    image_width: int = 640,
    image_height: int = 480,
) -> AnalyzeResponse:
    detections = [landmark_hand_to_detection(h) for h in hands_in]
    results = apply_scorer(score_detected_hands(detections, scoring_config))
    if not results:
        return AnalyzeResponse(hands=[], message="No hands provided.")

    overlay_b64 = None
    if include_overlay:
        blank = np.zeros((image_height, image_width, 3), dtype=np.uint8)
        annotated = annotate_with_coaching(
            blank, results, scoring_config, coaching_config, draw_all_overlays
        )
        overlay_b64 = encode_png_base64(annotated)

    return AnalyzeResponse(
        scoring_version=scoring_version(scoring_config),
        hands=[serialize_hand(r, scoring_config, coaching_config) for r in results],
        overlay_png_base64=overlay_b64,
    )


_VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".avi"})


def safe_video_suffix(suffix: str) -> str:
    """Keep temp-file suffixes on the upload allowlist.

    ``NamedTemporaryFile`` appends ``suffix`` to a path under the temp
    directory. A caller-supplied value with ``..`` or a separator would be
    resolved by the OS outside that directory.
    """
    if suffix in _VIDEO_SUFFIXES:
        return suffix
    return ".mp4"


def analyze_video_bytes(
    data: bytes,
    scoring_config: dict,
    coaching_config: dict,
    *,
    stride: int = 5,
    max_frames: int = 120,
    suffix: str = ".mp4",
) -> VideoAnalyzeResponse:
    suffix = safe_video_suffix(suffix)
    path: str | None = None
    cap: cv2.VideoCapture | None = None
    frames_out: List[VideoFrameScore] = []
    timeline: dict[str, list[Optional[float]]] = {}
    fps = 30.0
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            path = tmp.name
            tmp.write(data)

        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            raise ValueError("Could not open video file")

        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        fps = raw_fps if raw_fps > 1.0 else 30.0
        frame_idx = 0
        analyzed = 0

        with HandDetector(static_image_mode=False) as detector:
            while analyzed < max_frames:
                ok, frame = cap.read()
                if not ok:
                    break
                if frame_idx % stride == 0:
                    results = apply_scorer(analyze_hands(frame, detector, scoring_config))
                    hands = [
                        serialize_hand(r, scoring_config, coaching_config)
                        for r in results
                    ]
                    frames_out.append(
                        VideoFrameScore(frame_index=frame_idx, hands=hands)
                    )
                    for r in results:
                        timeline.setdefault(r.label, []).append(r.composite_score)
                    analyzed += 1
                frame_idx += 1
    finally:
        if cap is not None:
            cap.release()
        if path is not None:
            Path(path).unlink(missing_ok=True)

    if not frames_out:
        return VideoAnalyzeResponse(
            frames=[],
            timeline={},
            fps=fps,
            message="No frames could be analyzed from that video.",
        )

    progress_draft: SessionDraftOut | None = None
    try:
        draft = draft_from_video_frames(
            [f.model_dump() for f in frames_out],
            fps=fps,
            min_confidence=min_confidence(scoring_config),
        )
        if draft.hands:
            progress_draft = draft_to_out(draft, scoring_config)
    except ValueError:
        progress_draft = None

    coach_raw = coach_plan_for_video(
        progress_draft=progress_draft,
        frames=frames_out,
        scoring_config=scoring_config,
        coaching_config=coaching_config,
    )
    coach_plan = AnalyzeCoachPlanOut(**coach_raw) if coach_raw else None

    return VideoAnalyzeResponse(
        frames=frames_out,
        timeline=timeline,
        fps=fps,
        progress_draft=progress_draft,
        coach_plan=coach_plan,
    )
