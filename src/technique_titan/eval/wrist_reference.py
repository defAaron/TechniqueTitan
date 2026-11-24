"""Offline wrist measurements for captures with calibrated keyboard/forearm references."""
from __future__ import annotations

import numpy as np

from technique_titan.geometry import landmarks as L


def _unit(vector: np.ndarray) -> np.ndarray | None:
    length = np.linalg.norm(vector)
    return vector / length if np.isfinite(length) and length > 1e-8 else None


def reference_wrist_metrics(
    hand_xyz: np.ndarray, keyboard_up: np.ndarray | None, elbow_xyz: np.ndarray | None
) -> dict[str, float | None]:
    """Use a common metric frame and an upward normal measured from the keyboard.

    Positive height means the wrist is below the MCP line, in palm-width units.
    Positive lateral angle means the hand points toward the pinky relative to
    the forearm projected onto the keyboard. Missing references abstain.
    """
    result = {"wrist_height_delta": None, "wrist_lateral_deviation_deg": None}
    hand = np.asarray(hand_xyz, dtype=float)
    if hand.shape != (21, 3) or keyboard_up is None or not np.isfinite(hand).all():
        return result
    normal = np.asarray(keyboard_up, dtype=float)
    if normal.shape != (3,) or (up := _unit(normal)) is None:
        return result
    wrist = hand[L.WRIST]
    width = hand[L.PINKY_MCP] - hand[L.INDEX_MCP]
    span = np.linalg.norm(width)
    if span < 1e-8:
        return result
    knuckles = hand[list(L.ALL_MCPS)].mean(axis=0)
    result["wrist_height_delta"] = float((knuckles - wrist) @ up / span)
    if elbow_xyz is None or np.shape(elbow_xyz) != (3,):
        return result

    def projected(vector):
        return _unit(vector - (vector @ up) * up)

    forearm = projected(wrist - elbow_xyz)
    hand_axis = projected(hand[L.MIDDLE_MCP] - wrist)
    if forearm is None or hand_axis is None:
        return result
    side_axis = np.cross(up, forearm)
    pinky_side = (width @ side_axis) / span
    if abs(pinky_side) < 1e-6:
        return result
    lateral = (hand_axis @ side_axis) * np.sign(pinky_side)
    result["wrist_lateral_deviation_deg"] = float(np.degrees(np.arctan2(lateral, hand_axis @ forearm)))
    return result
