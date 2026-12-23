from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path
import re
import unicodedata
from typing import Literal, Mapping, TypeAlias
from urllib.parse import urlsplit

from src.core.ledger.source_refs import SourceRef


_PLACEMENT_LOCAL_ID = re.compile(r"^[a-z][a-z0-9-]{0,39}$")

PRIMITIVE_KINDS = {
    "featured_single": frozenset({"story"}), "grid_2": frozenset({"story"}),
    "steps": frozenset({"practice"}), "rows": frozenset({"update"}), "about": frozenset(),
}
KIND_FIELDS = {
    "story": frozenset({"title", "summary", "body", "before", "after", "how_it_works", "headline",
                        "eyebrow", "stat_pair", "status_line", "started_as", "today", "try_it",
                        "footer_links", "cta", "contact", "status", "team"}),
    "practice": frozenset({"title", "summary", "steps", "help", "cta"}),
    "update": frozenset({"summary", "row_label", "cta"}),
}
TYPE_CLASSES = frozenset({
    "fontSizeSmall", "fontSizeMedium", "fontSizeMediumPlus", "fontSizeLarge",
    "fontSizeXLarge", "fontSizeXLargePlus", "fontSizeXxLarge", "fontSizeXxLargePlus",
    "fontSizeSuper",
})
STAT_TYPE_CLASSES = frozenset({"fontSizeXLargePlus", "fontSizeXxLargePlus", "fontSizeSuper"})


def validate_type_class(value: str) -> str:
    if value not in TYPE_CLASSES:
        raise ValueError(f"Unknown SharePoint type class: {value!r}.")
    return value


def validate_stat_type_class(value: str) -> str:
    validate_type_class(value)
    if value not in STAT_TYPE_CLASSES:
        raise ValueError(f"Newsletter statistic requires a large type class: {value!r}.")
    return value


def validate_stat_capacity(section: object, count: int) -> None:
    primitive = getattr(section, "primitive", None)
    capacity = {"featured_single": 2, "grid_2": 1}.get(primitive) if isinstance(primitive, str) else None
    if capacity is not None and count > capacity:
        raise ValueError(f"stat_pair exceeds {primitive} capacity {capacity}.")


def validate_url(value: object, *, fragment: bool = False, allow_http: bool = False) -> str:
    if not isinstance(value, str) or not value or any(
        char.isspace() or unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value
    ):
        raise ValueError(f"Newsletter URL is invalid: {value!r}.")
    if fragment and re.fullmatch(r"#[A-Za-z0-9_,-]+", value):
        return value
    parsed = urlsplit(value)
    if parsed.scheme.casefold() not in ({"https", "http"} if allow_http else {"https"}) or not parsed.hostname:
        raise ValueError(f"Newsletter authored links must use https: {value!r}.")
    try:
        _ = parsed.port
    except ValueError as error:
        raise ValueError(f"Newsletter URL has an invalid port: {value!r}.") from error
    return value


def validate_placement_section_id(section_id: object) -> str:
    if not isinstance(section_id, str):
        raise ValueError("section id must be a string.")
    if _PLACEMENT_LOCAL_ID.fullmatch(section_id):
        return section_id
    if section_id.startswith("about:"):
        group_id = section_id.removeprefix("about:")
        if _PLACEMENT_LOCAL_ID.fullmatch(group_id):
            return section_id
    raise ValueError(f"section id has invalid format: {section_id!r}.")


class EvidenceLabel(str, Enum):
    MEASURED = "measured"
    REPORTED = "reported"
    ESTIMATED = "estimated"


class TextOrigin(str, Enum):
    AUTHORED = "authored"
    FACT = "fact"
    REFERENCE = "reference"
    GENERATED = "generated"


class RenderMode(str, Enum):
    ISSUE = "issue"
    REFERENCE_COMPARISON = "reference_comparison"


@dataclass(frozen=True, slots=True)
class SharePointConfig:
    site: str
    list_id: str
    drafts_visible_to_readers: bool = False


@dataclass(frozen=True, slots=True)
class BannerConfig:
    url: str
    alt: str
    site_id: str
    web_id: str
    list_id: str
    unique_id: str


@dataclass(frozen=True, slots=True)
class TitleWebPartTemplate:
    title: str = "{title}"
    topic: str = "{topic}"
    banner_url: str = "{banner_url}"
    banner_alt: str = "{banner_alt}"


@dataclass(frozen=True, slots=True)
class PageConfig:
    title: str
    topic: str
    banner: BannerConfig
    file_name: str = "issue-{issue:03d}.aspx"
    title_web_part: TitleWebPartTemplate = field(
        default_factory=TitleWebPartTemplate
    )


@dataclass(frozen=True, slots=True)
class PageIdentity:
    site: str
    list_id: str
    item_id: str
    file_name: str


@dataclass(frozen=True, slots=True)
class PagePin:
    identity: PageIdentity


@dataclass(frozen=True, slots=True)
class AudienceConfig:
    id: str
    description: str
    distribution_list: str


@dataclass(frozen=True, slots=True)
class SectionConfig:
    id: str
    title: str
    subtitle: str
    emphasis: str
    kinds: tuple[str, ...]
    min_items: int
    max_items: int
    primitive: str
    requires: tuple[str, ...]
    headline_max: int | None
    about_fields: tuple[str, ...]
    show_heading: bool | None = None
    anchor: str | None = None
    color: str | None = None


@dataclass(frozen=True, slots=True)
class TileConfig:
    item_id: str
    fact_id: str
    caption: str
    anchor_to: Literal["item", "section"] = "item"


@dataclass(frozen=True, slots=True)
class ArticlePlug:
    label: str
    url: str
    description: str
    links: tuple[ActionLink, ...] = ()


@dataclass(frozen=True, slots=True)
class ClosingConfig:
    title: str
    text: str
    link: ActionLink
    forward: str


@dataclass(frozen=True, slots=True)
class StaticLine:
    section: str
    label: str
    text: str
    url: str | None


@dataclass(frozen=True, slots=True)
class ActionLink:
    label: str
    url: str
    text_decoration: str | None = "none"
    allow_http: bool = False


@dataclass(frozen=True, slots=True)
class GroupConfig:
    id: str
    label: str
    members_label: str
    workstream_ids: tuple[str, ...]
    public_goal: str
    people: tuple[tuple[str, ...], ...]
    link: ActionLink | None
    in_scope_bar: bool
    story_label: str | None = None
    people_display: str | None = None


@dataclass(frozen=True, slots=True)
class PaletteConfig:
    accent: str
    groups: Mapping[str, str]
    status_tones: Mapping[str, tuple[str, str]]
    text_primary: str | None
    text_secondary: str | None
    surface: str | None
    card: str | None = None
    rail: str | None = None
    line: str | None = None
    ink: str | None = None
    stat: str | None = None
    before: str | None = None
    after: str | None = None
    tint: str | None = None


@dataclass(frozen=True, slots=True)
class TypographyConfig:
    font_family: str = (
        "Segoe UI, -apple-system, Roboto, Helvetica, Arial, sans-serif"
    )
    large: str = "fontSizeLarge"
    featured_stat: str = "fontSizeXxLargePlus"
    grid_stat: str = "fontSizeXLargePlus"
    caption: str = "fontSizeSmall"
    marker: str = "fontSizeSmall"
    pill: str = "fontSizeSmall"


@dataclass(frozen=True, slots=True)
class EditionConfig:
    schema_version: str
    edition_id: str
    program_id: str
    sharepoint: SharePointConfig
    audiences: tuple[AudienceConfig, ...]
    page: PageConfig
    intro: tuple[str, ...]
    scope_bar: bool
    sections: tuple[SectionConfig, ...]
    static_lines: tuple[StaticLine, ...]
    about_intro: str
    groups: tuple[GroupConfig, ...]
    about_closing: str
    footer: tuple[str, ...]
    ui_labels: Mapping[str, str]
    evidence_labels: Mapping[str, str]
    palette: PaletteConfig
    style_literals: tuple[str, ...]
    identifier_formats: tuple[str, ...]
    adoption_row_labels: tuple[str, ...]
    typography: TypographyConfig = field(default_factory=TypographyConfig)
    packet_email: Mapping[str, str] = field(default_factory=dict)
    downloads_dir: Path | None = None


@dataclass(frozen=True, slots=True)
class FactPeriod:
    start: date
    end: date


@dataclass(frozen=True, slots=True)
class ItemFact:
    id: str
    display: str
    caption: str
    label: EvidenceLabel
    label_date: date | None
    period: FactPeriod
    sources: tuple[SourceRef, ...]
    locator: str
    cite_url: str | None


@dataclass(frozen=True, slots=True)
class ItemStatus:
    text: str
    tone: Literal["green", "blue", "gray"]
    note: str | None


@dataclass(frozen=True, slots=True)
class ContactLine:
    label: str | None
    person: str
    url: str | None = None


@dataclass(frozen=True, slots=True)
class HelpConfig:
    text: str
    contact: str
    links: tuple[ActionLink, ...] = ()


@dataclass(frozen=True, slots=True)
class StoryItem:
    schema_version: str
    id: str
    program_id: str
    revision: int
    title: str
    summary: str | None
    owner: str
    team: str | None
    group: str
    workstream_ids: tuple[str, ...]
    status: ItemStatus | None
    headline: tuple[str, ...]
    cta: ActionLink | None
    contact: ContactLine | None
    facts: tuple[ItemFact, ...]
    kind_fields: Mapping[str, str]
    sensitivity: str
    eyebrow: str | None = None
    stat_pair: tuple[str, ...] = ()
    status_line: str | None = None
    started_as: str | None = None
    today: str | None = None
    how_it_works: str | None = None
    try_it: str | None = None
    footer_links: tuple[ActionLink, ...] = ()
    stat_size: str | None = None


@dataclass(frozen=True, slots=True)
class PracticeItem:
    schema_version: str
    id: str
    program_id: str
    revision: int
    title: str
    summary: str
    owner: str
    group: str
    steps: tuple[str, ...]
    help: HelpConfig | None
    cta: ActionLink | None
    sensitivity: str
    facts: tuple[ItemFact, ...] = ()


@dataclass(frozen=True, slots=True)
class UpdateItem:
    schema_version: str
    id: str
    program_id: str
    revision: int
    summary: str
    owner: str
    group: str
    as_of: date
    row_label: str | None
    cta: ActionLink | None
    sensitivity: str
    facts: tuple[ItemFact, ...] = ()


MagazineItem: TypeAlias = StoryItem | PracticeItem | UpdateItem


@dataclass(frozen=True, slots=True)
class IssuePlan:
    schema_version: str
    edition_id: str
    issue: int
    target_send_date: date
    slots: Mapping[str, tuple[str, ...]]
    about_latest: Mapping[str, str]
    scope_labels: Mapping[str, str]
    tiles: tuple[TileConfig, ...] = ()
    article_plugs: tuple[ArticlePlug, ...] = ()
    closing: ClosingConfig | None = None


@dataclass(frozen=True, slots=True)
class Placement:
    section_id: str
    issue: int

    def __post_init__(self) -> None:
        validate_placement_section_id(self.section_id)


@dataclass(frozen=True, slots=True)
class ResolvedPerson:
    entity_id: str
    display_name: str


@dataclass(frozen=True, slots=True)
class ResolvedItem:
    item: MagazineItem
    placement: Placement
    owner: ResolvedPerson
    contact: ResolvedPerson | None
    help_contact: ResolvedPerson | None
    references: Mapping[str, str]
    issue_references: Mapping[str, ResolvedPerson] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ResolvedIssue:
    edition: EditionConfig
    plan: IssuePlan
    items: tuple[ResolvedItem, ...]
    registry_slice: Mapping[str, ResolvedPerson]


@dataclass(frozen=True, slots=True)
class TextSpan:
    origin: TextOrigin
    path: str
    text: str
    item_id: str | None = None
    placement: Placement | None = None


@dataclass(frozen=True, slots=True)
class GateResult:
    gate_id: str
    passed: bool
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RenderManifest:
    schema_version: str
    edition_id: str
    issue: int
    revision: int
    input_digest: str
    renderer_version: str
    file_hashes: tuple[tuple[str, str], ...]
    render_digest: str


@dataclass(frozen=True, slots=True)
class RenderArtifacts:
    schema_version: str
    edition_id: str
    issue: int
    revision: int
    render_mode: RenderMode
    canvas_json: bytes
    payload_json: bytes
    preview_html: str
    expected_json: bytes
    manifest: RenderManifest
