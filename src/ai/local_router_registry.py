"""Opt-in observe-only registration for approved lexical local routing."""

from __future__ import annotations

import logging
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.ai.tiered_router import TierResult

if TYPE_CHECKING:
    from src.ai.structured_feature_runner import LocalRouter
    from src.core.keyword_topic_router import M365RoutingDecision


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LocalRouterRegistration:
    name: str
    feature: str
    task_class: str
    router: LocalRouter
    confidence_threshold: float
    artifact_identity: str


@dataclass(frozen=True, slots=True)
class ShadowRouterObservation:
    feature: str
    name: str
    artifact_identity: str
    state: str
    confidence: float | None = None


class LocalRouterRegistry:
    def __init__(self, registrations: tuple[LocalRouterRegistration, ...]) -> None:
        self._registrations: dict[tuple[str, str], LocalRouterRegistration] = {}
        for registration in registrations:
            key = (registration.feature, registration.task_class)
            if key in self._registrations or registration.name in {
                item.name for item in self._registrations.values()
            }:
                raise ValueError("Local router registration names and feature/task pairs must be unique.")
            if not registration.name or not registration.artifact_identity:
                raise ValueError("Local router registration needs a name and artifact identity.")
            if not math.isfinite(registration.confidence_threshold) or not 0 <= registration.confidence_threshold <= 1:
                raise ValueError("Local router confidence threshold must be between zero and one.")
            self._registrations[key] = registration

    def get(self, feature: str, task_class: str) -> LocalRouterRegistration | None:
        return self._registrations.get((feature, task_class))


class _IntentCatalogRouter:
    def route(self, request: Any) -> TierResult[dict[str, Any]] | None:
        if not isinstance(request, dict):
            return None
        from src.ai.intent_router import _route_known_intent

        prompt = request.get("user_prompt")
        if not isinstance(prompt, str):
            return None
        marker = "Natural-language request: "
        for line in prompt.splitlines():
            if line.startswith(marker):
                route = _route_known_intent(
                    line.removeprefix(marker), default_edition="", program_id=request.get("program_id", ""),
                )
                if route is not None:
                    return TierResult(value={"command": route.command, "args": list(route.args)}, confidence=1.0)
                break
        return None


class _M365TopicRouter:
    def route(self, request: Any) -> TierResult[dict[str, Any]] | None:
        from src.core.keyword_topic_router import M365RoutingDecision

        if not isinstance(request, M365RoutingDecision) or request.workstream_id is None:
            return None
        return TierResult(value={"workstream_id": request.workstream_id}, confidence=request.confidence)


class _LexicalRouter:
    def __init__(self, *, field: str, labels: dict[str, str]) -> None:
        self._field = field
        self._labels = labels

    def route(self, request: Any) -> TierResult[dict[str, Any]] | None:
        if not isinstance(request, dict) or not isinstance(request.get(self._field), str):
            return None
        text = request[self._field]
        labels = [label for word, label in self._labels.items() if re.search(rf"\b{word}\b", text, re.IGNORECASE)]
        if len(labels) != 1:
            return None
        return TierResult(value={"label": labels[0]}, confidence=0.9)


_REGISTRY = LocalRouterRegistry((
    LocalRouterRegistration("intent_catalog_v1", "intent_router", "classification", _IntentCatalogRouter(),
                            0.9, "intent_catalog:declarative-v1"),
    LocalRouterRegistration("m365_topic_v1", "m365_topic_router", "classification", _M365TopicRouter(),
                            0.9, "m365_topic:keyword-v1"),
    LocalRouterRegistration("prose_residual_v1", "prose_event_extractor", "extraction", _LexicalRouter(
        field="prose_text", labels={"risk": "risk", "decision": "decision", "milestone": "milestone",
                                   "incident": "incident", "dependency": "dependency", "commitment": "commitment"},
    ), 0.9, "prose_residual:lexical-v1"),
    LocalRouterRegistration("activity_label_v1", "activity_label", "classification", _LexicalRouter(
        field="text", labels={"email": "email", "meeting": "meeting", "transcript": "transcript",
                              "deployment": "deployment"},
    ), 0.9, "activity_label:lexical-v1"),
))


def configured_shadow_router(
    feature: str, task_class: str, *, environment: Mapping[str, str] | None = None,
) -> LocalRouterRegistration | None:
    values = os.environ if environment is None else environment
    if values.get("VERTEX_AI_LOCAL_ROUTER_SHADOW", "").strip().lower() not in {"1", "true", "yes"}:
        return None
    return _REGISTRY.get(feature, task_class)


def observe_keyword_routing(decision: M365RoutingDecision) -> None:
    registration = configured_shadow_router("m365_topic_router", "classification")
    if registration is None or decision.confidence_source != "keyword":
        return
    observation = ShadowRouterObservation(
        registration.feature, registration.name, registration.artifact_identity, "observed", decision.confidence,
    )
    LOGGER.info("local router shadow: %s %s %s %s confidence=%s",
                observation.feature, observation.name, observation.artifact_identity,
                observation.state, observation.confidence)
