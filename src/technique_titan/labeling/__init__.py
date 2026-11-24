"""Local keyboard-first labeling tool (trained-scorer spec TS2).

Run ``python -m technique_titan.labeling`` and open the printed URL.
"""

from .store import STAGING_COLUMNS, LabelError, LabelStore, validate_row

__all__ = ["STAGING_COLUMNS", "LabelError", "LabelStore", "validate_row"]
