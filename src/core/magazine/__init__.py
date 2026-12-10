"""Deterministic newsletter kernel."""

from src.core.magazine.gates import GateContext, evaluate_all
from src.core.magazine.metrics import EngagementRow, rewrite_engagement
from src.core.magazine.packets import Attestation, Packet, packet_by_id


__all__ = [
    "Attestation",
    "EngagementRow",
    "GateContext",
    "Packet",
    "evaluate_all",
    "packet_by_id",
    "rewrite_engagement",
]
