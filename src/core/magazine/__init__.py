"""Deterministic newsletter kernel."""

from src.core.magazine.feedback import (
    FeedbackDisposition,
    FeedbackRecord,
    append_feedback,
    load_feedback,
    render_feedback,
)
from src.core.magazine.gates import GateContext, evaluate_all
from src.core.magazine.metrics import EngagementRow, rewrite_engagement
from src.core.magazine.packets import Attestation, Packet, packet_by_id


__all__ = [
    "Attestation",
    "EngagementRow",
    "FeedbackDisposition",
    "FeedbackRecord",
    "GateContext",
    "Packet",
    "append_feedback",
    "evaluate_all",
    "load_feedback",
    "packet_by_id",
    "render_feedback",
    "rewrite_engagement",
]
