from __future__ import annotations
from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime, timezone
from string import Formatter
from uuid import UUID
import os
from pathlib import Path
import re
from typing import Any, Iterator, Mapping
import yaml
from src.core.exceptions import ConfigError
from src.core.ledger.source_refs import (ADOWorkItemRef, KustoQueryRef,
    OperatorAssertionRef, source_ref_from_dict, source_ref_to_dict,
    validate_typed_source_ref)
from src.core.people_directory_schema import load_people_directory
from src.core.people_entity_schema import (AliasStatus, CanonicalEntity,
    EntityAlias, EntityRedirect, EntityStatus, load_entities_document)
from src.core.people_namespace_bridge import resolve_ref_to_canonical_entity_id
from src.core.yaml_utils import load_yaml_mapping
from .models import (ActionLink, ArticlePlug, AudienceConfig, BannerConfig, ClosingConfig, ContactLine,
    KIND_FIELDS, PRIMITIVE_KINDS, validate_stat_capacity, validate_stat_type_class, validate_type_class, validate_url,
    EditionConfig, EvidenceLabel, FactPeriod, GroupConfig,
    HelpConfig, IssuePlan, ItemFact, ItemStatus, MagazineItem, PageConfig,
    PaletteConfig, Placement, PracticeItem, ResolvedIssue, ResolvedItem,
    ResolvedPerson, SectionConfig, SharePointConfig, StaticLine, StoryItem,
    TileConfig, TitleWebPartTemplate, TypographyConfig, UpdateItem)
_EDITION_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_ITEM_ID = re.compile(r"^itm-[a-z0-9-]{1,60}$")
_LOCAL_ID = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
_PERSON_TOKEN = re.compile(r"\{\{(person:[^}]+)\}\}")
_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}
_PRIMITIVE_KINDS = PRIMITIVE_KINDS
_KIND_FIELDS = KIND_FIELDS
def _mapping(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping.")
    return value
def _list(value: object, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list.")
    return value
def _str(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")
    return value
def _optional_str(value: object, name: str) -> str | None:
    return None if value is None else _str(value, name)
def _guid(value: object, name: str) -> str:
    text = _str(value, name)
    try:
        return str(UUID(text))
    except ValueError as error:
        raise ValueError(f"{name} must be a GUID.") from error
def _int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer.")
    return value
def _bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean.")
    return value
def _date(value: object, name: str) -> date:
    if isinstance(value, datetime):
        raise ValueError(f"{name} must be a calendar date.")
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a date.")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO calendar date.") from error
def _optional_date(value: object, name: str) -> date | None:
    return None if value is None else _date(value, name)
def _strings(value: object, name: str) -> tuple[str, ...]:
    return tuple(_str(item, name) for item in _list(value, name))
def _string_map(value: object, name: str) -> dict[str, str]:
    return {_str(key, f"{name} key"): _str(item, f"{name} value")
            for key, item in _mapping(value, name).items()}
def _template(value: object, name: str, allowed: frozenset[str]) -> str:
    template = _str(value, name)
    try:
        fields = tuple(
            field_name
            for _, field_name, _, _ in Formatter().parse(template)
            if field_name is not None
        )
    except ValueError as error:
        raise ValueError(f"{name} is not a valid template.") from error
    unknown = sorted(set(fields) - allowed)
    if unknown:
        raise ValueError(f"{name} contains unknown field {unknown[0]!r}.")
    return template
def _file_name_template(value: object) -> str:
    template = _template(
        value, "page.file_name",
        frozenset({"edition_id", "issue", "month", "year"}),
    )
    if Path(template).name != template or "\\" in template:
        raise ValueError("page.file_name must be a file name template.")
    if not template.casefold().endswith(".aspx"):
        raise ValueError("page.file_name must end in .aspx.")
    return template
def _title_web_part(value: object) -> TitleWebPartTemplate:
    defaults = TitleWebPartTemplate()
    if value is None:
        return defaults
    raw = _mapping(value, "page.title_web_part")
    allowed = frozenset(defaults.__dataclass_fields__)
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ValueError(
            f"page.title_web_part has unknown field {unknown[0]!r}."
        )
    return TitleWebPartTemplate(
        **{
            name: _template(
                raw.get(name, getattr(defaults, name)),
                f"page.title_web_part.{name}",
                frozenset({"title", "topic", "banner_url", "banner_alt"}),
            )
            for name in allowed
        }
    )
def _typography(value: object) -> TypographyConfig:
    defaults = TypographyConfig()
    if value is None:
        return defaults
    raw = _mapping(value, "typography")
    allowed = frozenset(defaults.__dataclass_fields__)
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ValueError(f"typography has unknown field {unknown[0]!r}.")
    result = TypographyConfig(**{
        name: (_str(raw.get(name, getattr(defaults, name)), f"typography.{name}") if name == "font_family"
               else validate_type_class(_str(raw.get(name, getattr(defaults, name)), f"typography.{name}")))
        for name in allowed
    })
    validate_stat_type_class(result.featured_stat)
    validate_stat_type_class(result.grid_stat)
    return result
def _id(value: object, pattern: re.Pattern[str], name: str) -> str:
    text = _str(value, name)
    if not pattern.fullmatch(text):
        raise ValueError(f"{name} has invalid format: {text!r}.")
    leaf = text.split("-", 1)[0].casefold()
    if text.casefold() in _RESERVED or leaf in _RESERVED:
        raise ValueError(f"{name} uses a Windows-reserved name: {text!r}.")
    return text
def _schema_version(payload: Mapping[str, Any]) -> str:
    version = _str(payload.get("schema_version"), "schema_version")
    if version.split(".", 1)[0] != "1":
        raise ValueError(f"Unsupported schema_version {version!r}.")
    return version
def _safe_path(root: Path, *parts: str) -> Path:
    resolved_root = root.resolve()
    target = resolved_root.joinpath(*parts).resolve()
    if not target.is_relative_to(resolved_root):
        raise ValueError("Magazine path escapes its program root.")
    return target
def _link(payload: object, name: str, *, allow_http: bool = False) -> ActionLink:
    raw = _mapping(payload, name)
    url = _str(raw.get("url"), f"{name}.url")
    validate_url(url, allow_http=allow_http and raw.get("allow_http") is True)
    decoration = raw.get("text_decoration", "none")
    if decoration is not None and decoration != "none":
        raise ValueError(f"{name}.text_decoration must be none or null.")
    return ActionLink(
        label=_str(raw.get("label"), f"{name}.label"),
        url=url,
        text_decoration=decoration,
        allow_http=_bool(raw.get("allow_http", False), f"{name}.allow_http") if allow_http else False,
    )
def _optional_link(payload: object, name: str) -> ActionLink | None: return None if payload is None else _link(payload, name)
def _card_link(payload: object, name: str) -> ActionLink:
    raw = _mapping(payload, name)
    url = _str(raw.get("url"), f"{name}.url")
    validate_url(url, fragment=name == "footer_links")
    return ActionLink(_str(raw.get("label"), f"{name}.label"), url)
def _tile(value: object) -> TileConfig:
    raw = _mapping(value, "tile")
    anchor_to = raw.get("anchor_to", "item")
    if anchor_to not in ("item", "section"):
        raise ValueError("tile.anchor_to must be item or section.")
    return TileConfig(_id(raw.get("item_id"), _ITEM_ID, "tile.item_id"),
        _id(raw.get("fact_id"), _LOCAL_ID, "tile.fact_id"),
        _str(raw.get("caption"), "tile.caption"), anchor_to)
def _article_plug(value: object) -> ArticlePlug:
    raw = _mapping(value, "article plug")
    return ArticlePlug(_str(raw.get("label"), "article plug.label"),
        validate_url(_str(raw.get("url"), "article plug.url")),
        _str(raw.get("description"), "article plug.description"),
        tuple(_card_link(link, "article plug.links") for link in _list(raw.get("links") or [], "article plug.links")))
def _closing(value: object) -> ClosingConfig | None:
    if value is None:
        return None
    raw = _mapping(value, "closing")
    return ClosingConfig(_str(raw.get("title"), "closing.title"),
        _str(raw.get("text"), "closing.text"), _link(raw.get("link"), "closing.link"),
        _str(raw.get("forward"), "closing.forward"))
def _parse_section(raw_value: object, index: int) -> SectionConfig:
    raw = _mapping(raw_value, f"sections[{index}]")
    section_id = _id(raw.get("id"), _LOCAL_ID, "section id")
    kinds = _strings(raw.get("kinds") or [], f"{section_id}.kinds")
    primitive = _str(raw.get("pick"), f"{section_id}.pick")
    if primitive not in _PRIMITIVE_KINDS:
        raise ValueError(f"{section_id} uses unknown primitive {primitive!r}.")
    allowed = _PRIMITIVE_KINDS[primitive]
    if bool(kinds) != bool(allowed) or (allowed and not set(kinds) <= allowed):
        raise ValueError(f"{section_id} kinds are incompatible with {primitive}.")
    if any(kind not in _KIND_FIELDS for kind in kinds):
        raise ValueError(f"{section_id} contains an unknown kind.")
    requires = _strings(raw.get("requires") or [], f"{section_id}.requires")
    available = set(_KIND_FIELDS[kinds[0]]) if kinds else set()
    for kind in kinds[1:]:
        available.intersection_update(_KIND_FIELDS[kind])
    missing = sorted(set(requires) - available)
    if missing:
        raise ValueError(f"{section_id} requires unavailable field {missing[0]!r}.")
    minimum = _int(raw.get("min", 0), f"{section_id}.min")
    maximum = _int(raw.get("max", 0), f"{section_id}.max")
    if minimum < 0 or maximum < 0 or maximum < minimum:
        raise ValueError(f"{section_id} has invalid min/max bounds.")
    headline_raw = raw.get("headline_max")
    section = SectionConfig(
        section_id, _str(raw.get("title"), f"{section_id}.title"),
        _str(raw.get("subtitle"), f"{section_id}.subtitle"),
        _str(raw.get("emphasis"), f"{section_id}.emphasis"), kinds, minimum,
        maximum, primitive, requires,
        None if headline_raw is None else
        _int(headline_raw, f"{section_id}.headline_max"),
        _strings(raw.get("about_fields") or [], f"{section_id}.about_fields"),
        None if raw.get("show_heading") is None else _bool(raw["show_heading"], f"{section_id}.show_heading"),
        _optional_str(raw.get("anchor"), f"{section_id}.anchor"),
        _optional_str(raw.get("color"), f"{section_id}.color"),
    )
    if section.anchor is not None:
        from .card_templates import anchor_slug
        if section.anchor != anchor_slug(section.title):
            raise ValueError(f"{section_id}: section.anchor must equal the generated heading slug.")
    if section.headline_max is not None:
        validate_stat_capacity(section, section.headline_max)
    return section
def _audience(value: object) -> AudienceConfig:
    raw = _mapping(value, "audience")
    return AudienceConfig(_id(raw.get("id"), _LOCAL_ID, "audience id"),
        _str(raw.get("description"), "audience.description"),
        _str(raw.get("distribution_list"), "audience.distribution_list"))
def _group(value: object) -> GroupConfig:
    raw = _mapping(value, "group")
    return GroupConfig(
        _id(raw.get("id"), _LOCAL_ID, "group id"),
        _str(raw.get("label"), "group.label"),
        _str(raw.get("members_label"), "group.members_label"),
        _strings(raw.get("workstream_ids") or [], "workstream id"),
        _str(raw.get("public_goal"), "group.public_goal"),
        tuple(_strings(group, "people group") for group in
              _list(raw.get("people"), "group.people")),
        _optional_link(raw.get("link"), "group.link"),
        _bool(raw.get("in_scope_bar"), "group.in_scope_bar"),
        _optional_str(raw.get("story_label"), "group.story_label"),
        _optional_str(raw.get("people_display"), "group.people_display"),
    )
def load_edition(program_root: Path, edition_id: str) -> EditionConfig:
    """Load and validate one magazine edition descriptor."""
    edition_id = _id(edition_id, _EDITION_ID, "edition id")
    path = _safe_path(program_root, "magazine", "editions", edition_id,
                      "edition.yaml")
    raw = load_yaml_mapping(path)
    version = _schema_version(raw)
    for key in ("tiles", "article_plugs", "closing"):
        if key in raw:
            raise ValueError(f"edition.{key} moved to issue plan.yaml.")
    if raw.get("edition_id") != edition_id:
        raise ValueError("edition_id in the descriptor does not match its path.")
    program_id = _id(raw.get("program_id"), _EDITION_ID, "program id")
    sharepoint = _mapping(raw.get("sharepoint"), "sharepoint")
    page = _mapping(raw.get("page"), "page")
    banner = _mapping(page.get("banner"), "page.banner")
    for key in ("description", "description_policy"):
        if key in page or key in raw:
            raise ValueError(f"page.{key} was removed; SharePoint generates the description.")
    palette_raw = _mapping(raw.get("palette"), "palette")
    tones: dict[str, tuple[str, str]] = {}
    for tone, colors in _mapping(palette_raw.get("status_tones"),
                                 "palette.status_tones").items():
        values = _strings(colors, "status tone")
        if len(values) != 2:
            raise ValueError("Each status tone must contain background and foreground.")
        tones[_str(tone, "status tone key")] = (values[0], values[1])
    palette = PaletteConfig(
        accent=_str(palette_raw.get("accent"), "palette.accent"),
        groups=_string_map(palette_raw.get("groups"), "palette.groups"),
        status_tones=tones,
        text_primary=_optional_str(
            palette_raw.get("text_primary"), "palette.text_primary"
        ),
        text_secondary=_optional_str(
            palette_raw.get("text_secondary"), "palette.text_secondary"
        ),
        surface=_optional_str(
            palette_raw.get("surface"), "palette.surface"
        ),
        **{key: _optional_str(palette_raw.get(key), f"palette.{key}")
           for key in ("card", "rail", "line", "ink", "stat", "before", "after", "tint")},
    )
    sections = tuple(
        _parse_section(section, index)
        for index, section in enumerate(_list(raw.get("sections"), "sections"))
    )
    if len({section.id for section in sections}) != len(sections):
        raise ValueError("Section IDs must be unique.")
    audiences = tuple(_audience(value) for value in
                      _list(raw.get("audiences"), "audiences"))
    groups = tuple(_group(value) for value in _list(raw.get("groups"), "groups"))
    if len({group.id for group in groups}) != len(groups):
        raise ValueError("Group IDs must be unique.")
    labels = _string_map(raw.get("evidence_labels"), "evidence_labels")
    if set(labels) != {label.value for label in EvidenceLabel}:
        raise ValueError("evidence_labels must define measured, reported and estimated.")
    if len(set(labels.values())) != len(labels):
        raise ValueError("evidence label display text must be distinct.")
    magazine_raw = raw.get("magazine")
    magazine = (
        {}
        if magazine_raw is None
        else _mapping(magazine_raw, "magazine")
    )
    configured_downloads = magazine.get("downloads_dir")
    downloads_dir = (
        None
        if configured_downloads is None
        else Path(_str(
            configured_downloads,
            "magazine.downloads_dir",
        )).expanduser().resolve()
    )
    return EditionConfig(
        version, edition_id, program_id,
        SharePointConfig(_str(sharepoint.get("site"), "sharepoint.site"),
                         _str(sharepoint.get("list_id"), "sharepoint.list_id"),
                         _bool(
                             sharepoint.get("drafts_visible_to_readers", False),
                             "sharepoint.drafts_visible_to_readers",
                         )),
        audiences,
        PageConfig(
            _str(page.get("title"), "page.title"),
            _str(page.get("topic"), "page.topic"),
            BannerConfig(
                _str(banner.get("url"), "page.banner.url"),
                _str(banner.get("alt"), "page.banner.alt"),
                _guid(banner.get("site_id"), "page.banner.site_id"),
                _guid(banner.get("web_id"), "page.banner.web_id"),
                _guid(banner.get("list_id"), "page.banner.list_id"),
                _guid(banner.get("unique_id"), "page.banner.unique_id"),
            ),
            _file_name_template(
                page.get("file_name", "issue-{issue:03d}.aspx")
            ),
            _title_web_part(page.get("title_web_part")),
        ),
        _strings(raw.get("intro"), "intro"),
        _bool(raw.get("scope_bar", False), "scope_bar"), sections,
        tuple(StaticLine(
            _str(line.get("section"), "static line section"),
            _str(line.get("label"), "static line label"),
            _str(line.get("text"), "static line text"),
            _optional_str(line.get("url"), "static line url"))
            for line in map(lambda value: _mapping(value, "static line"),
                            _list(raw.get("static_lines") or [], "static_lines"))),
        _str(raw.get("about_intro"), "about_intro"), groups,
        _str(raw.get("about_closing"), "about_closing"),
        _strings(raw.get("footer") or [], "footer"),
        _string_map(raw.get("ui_labels"), "ui_labels"), labels, palette,
        _strings(raw.get("style_literals"), "style literal"),
        _strings(raw.get("identifier_formats"), "identifier format"),
        _strings(raw.get("adoption_row_labels"), "adoption row label"),
        _typography(raw.get("typography")),
        _string_map(raw.get("packet_email") or {}, "packet_email"),
        downloads_dir,
    )
def _fact(value: object, index: int) -> ItemFact:
    raw = _mapping(value, f"facts[{index}]")
    sources = tuple(
        source_ref_from_dict(_mapping(source, "source"))
        for source in _list(raw.get("sources"), "fact.sources")
    )
    if not sources:
        raise ValueError(f"Fact {index} requires at least one source.")
    for source in sources:
        validate_typed_source_ref(source)
        if not isinstance(source, (ADOWorkItemRef, KustoQueryRef, OperatorAssertionRef)):
            raise ValueError("Newsletter facts accept ADO, Kusto or operator sources only.")
        if isinstance(source, ADOWorkItemRef) and source.revision is None:
            raise ValueError("ADO newsletter facts require a revision.")
    label = EvidenceLabel(_str(raw.get("label"), "fact.label"))
    if label is EvidenceLabel.MEASURED and not any(
        isinstance(source, (ADOWorkItemRef, KustoQueryRef)) for source in sources
    ):
        raise ValueError("measured facts require ADO or Kusto evidence.")
    if all(isinstance(source, OperatorAssertionRef) for source in sources) and (
        label is not EvidenceLabel.REPORTED
    ):
        raise ValueError("Operator-only facts must be reported.")
    period = _mapping(raw.get("period"), "fact.period")
    return ItemFact(
        _id(raw.get("id"), _LOCAL_ID, "fact id"),
        _str(raw.get("display"), "fact.display"),
        _str(raw.get("caption"), "fact.caption"), label,
        _optional_date(raw.get("label_date"), "fact.label_date"),
        FactPeriod(_date(period.get("from"), "fact.period.from"),
                   _date(period.get("to"), "fact.period.to")),
        sources, _str(raw.get("locator"), "fact.locator"),
        _optional_str(raw.get("cite_url"), "fact.cite_url"),
    )
def _status(payload: object) -> ItemStatus | None:
    if payload is None:
        return None
    raw = _mapping(payload, "status")
    tone = _str(raw.get("tone"), "status.tone")
    if tone not in {"green", "blue", "gray"}:
        raise ValueError("status.tone must be green, blue or gray.")
    return ItemStatus(_str(raw.get("text"), "status.text"),
        tone,  # type: ignore[arg-type]
        _optional_str(raw.get("note"), "status.note"))
def _contact(payload: object) -> ContactLine | None:
    if payload is None:
        return None
    raw = _mapping(payload, "contact")
    url = _optional_str(raw.get("url"), "contact.url")
    if url is not None:
        validate_url(url)
    return ContactLine(_optional_str(raw.get("label"), "contact.label"),
                       _str(raw.get("person"), "contact.person"),
                       url)
def _item_common(raw: dict[str, Any]) -> dict[str, Any]:
    revision = _int(raw.get("revision"), "revision")
    if revision < 1:
        raise ValueError("revision must be positive.")
    return {
        "schema_version": _schema_version(raw),
        "id": _id(raw.get("id"), _ITEM_ID, "item id"),
        "program_id": _id(raw.get("program_id"), _EDITION_ID, "program id"),
        "revision": revision, "owner": _str(raw.get("owner"), "owner"),
        "group": _id(raw.get("group"), _LOCAL_ID, "group id"),
        "sensitivity": _str(raw.get("sensitivity"), "sensitivity"),
    }
def item_from_payload(payload: Mapping[str, Any]) -> MagazineItem:
    """Decode and validate a magazine item payload."""
    raw = dict(payload)
    common = _item_common(raw)
    kind = _str(raw.get("kind"), "kind")
    if kind == "story":
        kind_fields = _mapping(raw.get("kind_fields") or {}, "kind_fields")
        ids = _strings(raw.get("stat_pair") or [], "stat_pair")
        facts = tuple(_fact(fact, index) for index, fact in enumerate(_list(raw.get("facts") or [], "facts")))
        if ids and (len(ids) != len(set(ids)) or set(ids) - {fact.id for fact in facts}):
            raise ValueError(f"{common['id']}: stat_pair contains unknown or duplicate fact IDs.")
        return StoryItem(
            **common,
            title=_str(raw.get("title"), "title"),
            summary=_optional_str(raw.get("summary"), "summary"),
            team=_optional_str(raw.get("team"), "team"),
            workstream_ids=_strings(raw.get("workstream_ids") or [],
                                    "workstream id"),
            status=_status(raw.get("status")),
            headline=_strings(raw.get("headline") or [], "headline"),
            cta=None if raw.get("cta") is None else _link(raw["cta"], "cta", allow_http=True),
            contact=_contact(raw.get("contact")),
            facts=facts,
            kind_fields={
                _str(key, "kind field"): _str(value, f"kind_fields.{key}")
                for key, value in kind_fields.items()
            },
            eyebrow=_optional_str(raw.get("eyebrow"), "eyebrow"),
            stat_pair=ids,
            status_line=_optional_str(raw.get("status_line"), "status_line"),
            started_as=_optional_str(raw.get("started_as"), "started_as"),
            today=_optional_str(raw.get("today"), "today"),
            how_it_works=_optional_str(raw.get("how_it_works"), "how_it_works"),
            try_it=_optional_str(raw.get("try_it"), "try_it"),
            footer_links=tuple(_card_link(value, "footer_links") for value in
                               _list(raw.get("footer_links") or [], "footer_links")),
            stat_size=(None if raw.get("stat_size") is None else validate_stat_type_class(_str(raw["stat_size"], "stat_size"))),
        )
    if kind == "practice":
        steps = _strings(raw.get("steps"), "step")
        if not 3 <= len(steps) <= 7:
            raise ValueError("practice steps must contain 3 to 7 entries.")
        help_raw = raw.get("help")
        help_value = None
        if help_raw is not None:
            help_payload = _mapping(help_raw, "help")
            help_value = HelpConfig(
                _str(help_payload.get("text"), "help.text"),
                _str(help_payload.get("contact"), "help.contact"),
                tuple(_card_link(link, "help.links") for link in _list(help_payload.get("links") or [], "help.links")))
        return PracticeItem(
            **common,
            title=_str(raw.get("title"), "title"),
            summary=_str(raw.get("summary"), "summary"),
            steps=steps,
            help=help_value,
            cta=None if raw.get("cta") is None else _link(raw["cta"], "cta", allow_http=True),
            facts=tuple(
                _fact(fact, index)
                for index, fact in enumerate(_list(raw.get("facts") or [], "facts"))
            ),
        )
    if kind == "update":
        return UpdateItem(
            **common,
            summary=_str(raw.get("summary"), "summary"),
            as_of=_date(raw.get("as_of"), "as_of"),
            row_label=_optional_str(raw.get("row_label"), "row_label"),
            cta=None if raw.get("cta") is None else _link(raw["cta"], "cta", allow_http=True),
            facts=tuple(
                _fact(fact, index)
                for index, fact in enumerate(_list(raw.get("facts") or [], "facts"))
            ),
        )
    raise ValueError(f"Unknown magazine item kind: {kind!r}.")
def load_item(program_root: Path, item_id: str) -> MagazineItem:
    """Load and validate one magazine item."""
    item_id = _id(item_id, _ITEM_ID, "item id")
    item = item_from_payload(load_yaml_mapping(_safe_path(
        program_root, "magazine", "items", f"{item_id}.yaml"
    )))
    if item.id != item_id:
        raise ValueError("item id does not match its path.")
    return item
def load_plan(program_root: Path, edition_id: str, issue: int) -> IssuePlan:
    """Load and validate a newsletter issue plan."""
    edition_id = _id(edition_id, _EDITION_ID, "edition id")
    if isinstance(issue, bool) or not isinstance(issue, int) or issue < 1:
        raise ValueError("issue must be a positive integer.")
    raw = load_yaml_mapping(_safe_path(
        program_root, "magazine", "editions", edition_id, "issues",
        f"issue_{issue:03d}", "plan.yaml",
    ))
    return plan_from_payload(raw, edition_id, issue)


def plan_from_payload(raw: Mapping[str, object], edition_id: str | None = None, issue: int | None = None) -> IssuePlan:
    """Validate issue plan content before a supported authoring write."""
    edition_id = edition_id or _id(raw.get("edition_id"), _EDITION_ID, "edition id")
    issue = issue or _int(raw.get("issue"), "issue")
    if raw.get("edition_id") != edition_id or raw.get("issue") != issue:
        raise ValueError("plan identity does not match its path.")
    slots = {
        _id(key, _LOCAL_ID, "section id"): tuple(
            _id(item_id, _ITEM_ID, "item id")
            for item_id in _list(items, "slot")
        )
        for key, items in _mapping(raw.get("slots"), "slots").items()
    }
    placed = [item_id for item_ids in slots.values() for item_id in item_ids]
    if len(placed) != len(set(placed)):
        raise ValueError("An item cannot be placed more than once in an issue.")
    return IssuePlan(
        _schema_version(raw), edition_id, issue,
        _date(raw.get("target_send_date"), "target_send_date"), slots,
        {
            _str(group, "about_latest group"): _id(
                item_id, _ITEM_ID, "item id"
            )
            for group, item_id in
            _mapping(raw.get("about_latest") or {}, "about_latest").items()
        },
        _string_map(raw.get("scope_labels") or {}, "scope_labels"),
        tuple(_tile(value) for value in _list(raw.get("tiles") or [], "tiles")),
        tuple(_article_plug(value) for value in _list(raw.get("article_plugs") or [], "article_plugs")),
        _closing(raw.get("closing")),
    )
def _registry_documents(program_root: Path) -> tuple[tuple[CanonicalEntity, ...],
    tuple[EntityRedirect, ...], dict[str, str], Path]:
    repo_root = program_root.parent.parent
    directory_path = next((
        path for path in (
            program_root / "people_directory.yaml",
            repo_root / "knowledge" / "people_directory.yaml",
        ) if path.is_file()
    ), None)
    if directory_path is None:
        raise ValueError("people_directory.yaml is required for magazine resolution.")
    directory = load_people_directory(directory_path)
    if directory is None:
        raise ValueError("people_directory.yaml is empty.")
    raw_people = _list(load_yaml_mapping(directory_path).get("people"), "people")
    aliases_by_id: dict[str, list[str]] = {}
    display_names: dict[str, str] = {}
    for raw_person, person in zip(raw_people, directory.people, strict=True):
        payload = _mapping(raw_person, "person")
        if not person.entity_id or person.display_name is None:
            continue
        aliases = payload.get("aliases") or ()
        values = _list(aliases, "aliases") if isinstance(aliases, list) else list(aliases)
        if person.alias:
            values.insert(0, person.alias)
        aliases_by_id[person.entity_id] = [str(value) for value in values]
        display_names[person.entity_id] = person.display_name
    entity_path = next((
        path for path in (
            program_root / "entities.yaml",
            repo_root / "knowledge" / "entities.yaml",
        ) if path.is_file()
    ), None)
    document = load_entities_document(entity_path) if entity_path else None
    if document is not None:
        return document.entities, document.redirects, display_names, directory_path
    stamp = datetime(2000, 1, 1, tzinfo=timezone.utc)
    entities = tuple(
        CanonicalEntity(
            "synthetic", entity_id, "person", display_name,
            tuple(EntityAlias(alias, "legacy", AliasStatus.ACTIVE, None, None,
                              "fixture", None, stamp, stamp, "fixture")
                  for alias in aliases_by_id.get(entity_id, ())),
            "org", stamp,
        )
        for entity_id, display_name in display_names.items()
    )
    return entities, (), display_names, directory_path
def _resolve_person(ref: str, *, entities: tuple[CanonicalEntity, ...],
    redirects: tuple[EntityRedirect, ...],
    display_names: Mapping[str, str]) -> ResolvedPerson:
    resolution = resolve_ref_to_canonical_entity_id(
        ref, entities=entities, redirects=redirects
    )
    if resolution.canonical_entity_id is None:
        raise ValueError(f"Unresolved person reference: {ref!r}.")
    entity = next((
        value for value in entities
        if value.entity_id == resolution.canonical_entity_id
    ), None)
    if entity is None or entity.status is EntityStatus.TOMBSTONED:
        raise ValueError(f"Resolved person is unavailable: {ref!r}.")
    display_name = display_names.get(entity.entity_id)
    if display_name is None:
        raise ValueError(f"Resolved person has no display name: {ref!r}.")
    rendered_name = re.sub(r"\s+\([^()]+\)\s*$", "", display_name).strip()
    if not rendered_name:
        raise ValueError(f"Resolved person has no renderable display name: {ref!r}.")
    return ResolvedPerson(entity.entity_id, rendered_name)
def _walk_strings(value: object) -> Iterator[str]:
    if isinstance(value, str): yield value
    elif is_dataclass(value):
        for field in fields(value):
            yield from _walk_strings(getattr(value, field.name))
    elif isinstance(value, Mapping):
        for key, child in value.items():
            yield from _walk_strings(key)
            yield from _walk_strings(child)
    elif isinstance(value, (tuple, list)):
        for child in value:
            yield from _walk_strings(child)
def _person_refs(value: object) -> tuple[str, ...]:
    return tuple(sorted({
        ref for text in _walk_strings(value) for ref in _PERSON_TOKEN.findall(text)
    }))
def resolve_issue(program_root: Path, edition: EditionConfig,
                  plan: IssuePlan) -> ResolvedIssue:
    """Resolve all placed items, person names and references for one issue."""
    if edition.program_id != program_root.resolve().name:
        raise ValueError("Edition program_id does not match the program root.")
    if edition.edition_id != plan.edition_id:
        raise ValueError("Plan edition_id does not match the edition.")
    sections = {section.id: section for section in edition.sections}
    groups = {group.id for group in edition.groups}
    unknown = sorted(set(plan.slots) - set(sections))
    if unknown:
        raise ValueError(f"Plan references unknown section {unknown[0]!r}.")
    entities, redirects, display_names, _ = _registry_documents(program_root)
    cache: dict[str, ResolvedPerson] = {}
    def resolve(ref: str) -> ResolvedPerson:
        if ref not in cache:
            cache[ref] = _resolve_person(
                ref, entities=entities, redirects=redirects,
                display_names=display_names,
            )
        return cache[ref]
    resolved_items: list[ResolvedItem] = []
    registry: dict[str, ResolvedPerson] = {}
    for section in edition.sections:
        section_id = section.id
        item_ids = plan.slots.get(section_id, ())
        for item_id in item_ids:
            item = load_item(program_root, item_id)
            if item.program_id != edition.program_id:
                raise ValueError(
                    f"Item {item.id} program_id does not match "
                    f"{edition.program_id!r}."
                )
            if item.group not in groups:
                raise ValueError(
                    f"Item {item.id} references unknown group {item.group!r}."
                )
            kind = ("story" if isinstance(item, StoryItem) else
                    "practice" if isinstance(item, PracticeItem) else "update")
            if kind not in section.kinds:
                raise ValueError(
                    f"Item {item.id} kind {kind!r} is not allowed in "
                    f"{section_id!r}."
                )
            owner = resolve(item.owner)
            registry[item.owner] = registry[owner.entity_id] = owner
            contact = (
                resolve(item.contact.person)
                if isinstance(item, StoryItem) and item.contact else None
            )
            help_contact = (
                resolve(item.help.contact)
                if isinstance(item, PracticeItem) and item.help else None
            )
            refs = _person_refs(item)
            references = {
                f"{{{{{ref}}}}}": resolve(ref).display_name for ref in refs
            }
            references[f"{{{{{item.owner}}}}}"] = owner.display_name
            for ref in refs:
                person = resolve(ref)
                registry[ref] = registry[person.entity_id] = person
            resolved_items.append(ResolvedItem(
                item, Placement(section_id, plan.issue), owner, contact,
                help_contact, references))
    group_refs = {
        ref for group in edition.groups
        for people_group in group.people for ref in people_group
    }
    for ref in group_refs | set(_person_refs(edition)) | set(_person_refs(plan)):
        person = resolve(ref)
        registry[ref] = registry[person.entity_id] = person
    placed_ids = {resolved.item.id for resolved in resolved_items}
    for group_id, latest_item in plan.about_latest.items():
        if group_id not in groups:
            raise ValueError(f"about_latest references unknown group {group_id!r}.")
        if latest_item not in placed_ids:
            try:
                item = load_item(program_root, latest_item)
            except ConfigError as error:
                raise ValueError(
                    f"about_latest references unplaced item {latest_item!r}."
                ) from error
            if item.program_id != edition.program_id:
                raise ValueError(
                    f"Item {item.id} program_id does not match "
                    f"{edition.program_id!r}."
                )
            if item.group != group_id:
                raise ValueError(
                    f"about_latest item {item.id!r} belongs to "
                    f"{item.group!r}, not {group_id!r}."
                )
            if not isinstance(item, UpdateItem):
                raise ValueError(
                    f"about_latest-only item {item.id!r} must be an update."
                )
            owner = resolve(item.owner)
            registry[item.owner] = registry[owner.entity_id] = owner
            refs = _person_refs(item)
            references = {
                f"{{{{{ref}}}}}": resolve(ref).display_name for ref in refs
            }
            references[f"{{{{{item.owner}}}}}"] = owner.display_name
            for ref in refs:
                person = resolve(ref)
                registry[ref] = registry[person.entity_id] = person
            resolved_items.append(ResolvedItem(
                item,
                Placement(f"about:{group_id}", plan.issue),
                owner,
                None,
                None,
                references,
            ))
            placed_ids.add(item.id)
    resolved_items = [
        replace(item, issue_references=dict(registry)) for item in resolved_items
    ]
    return ResolvedIssue(edition, plan, tuple(resolved_items), registry)
def _link_payload(link: ActionLink | None) -> dict[str, Any] | None:
    if link is None:
        return None
    payload: dict[str, Any] = {"label": link.label, "url": link.url}
    if link.text_decoration != "none":
        payload["text_decoration"] = link.text_decoration
    if getattr(link, "allow_http", False):
        payload["allow_http"] = True
    return payload
def _fact_payload(fact: ItemFact) -> dict[str, Any]:
    return {
        "id": fact.id, "display": fact.display,
        "caption": fact.caption, "label": fact.label.value,
        "label_date": fact.label_date.isoformat() if fact.label_date else None,
        "period": {"from": fact.period.start.isoformat(),
                   "to": fact.period.end.isoformat()},
        "sources": [source_ref_to_dict(source) for source in fact.sources],
        "locator": fact.locator, "cite_url": fact.cite_url,
    }
def item_to_payload(item: MagazineItem) -> dict[str, Any]:
    common = {
        "schema_version": item.schema_version, "id": item.id,
        "program_id": item.program_id, "revision": item.revision,
        "owner": item.owner, "group": item.group,
        "sensitivity": item.sensitivity,
    }
    if isinstance(item, StoryItem):
        return {
            **common, "kind": "story", "title": item.title,
            "summary": item.summary, "team": item.team,
            "workstream_ids": list(item.workstream_ids),
            "status": None if item.status is None else {
                "text": item.status.text, "tone": item.status.tone,
                "note": item.status.note},
            "headline": list(item.headline),
            "cta": _link_payload(item.cta),
            "contact": None if item.contact is None else {
                "label": item.contact.label, "person": item.contact.person, "url": item.contact.url},
            "facts": [_fact_payload(fact) for fact in item.facts],
            "kind_fields": dict(item.kind_fields),
            "eyebrow": item.eyebrow, "stat_pair": list(item.stat_pair),
            "status_line": item.status_line, "started_as": item.started_as,
            "today": item.today, "how_it_works": item.how_it_works,
            "try_it": item.try_it,
            "footer_links": [_link_payload(link) for link in item.footer_links],
            "stat_size": item.stat_size,
        }
    if isinstance(item, PracticeItem):
        return {
            **common, "kind": "practice", "title": item.title,
            "summary": item.summary, "steps": list(item.steps),
            "help": None if item.help is None else {
                "text": item.help.text, "contact": item.help.contact,
                "links": [_link_payload(link) for link in item.help.links]},
            "cta": _link_payload(item.cta),
            "facts": [_fact_payload(fact) for fact in item.facts],
        }
    return {
        **common, "kind": "update", "summary": item.summary,
        "as_of": item.as_of.isoformat(), "row_label": item.row_label,
        "cta": _link_payload(item.cta),
        "facts": [_fact_payload(fact) for fact in item.facts],
    }
def write_item(program_root: Path, item: MagazineItem) -> Path:
    """Atomically write a validated item at its next revision."""
    validated = item_from_payload(item_to_payload(item))
    target = _safe_path(program_root, "magazine", "items", f"{validated.id}.yaml")
    if target.is_file():
        current = load_item(program_root, validated.id)
        next_item = replace(validated, revision=current.revision + 1)
    else:
        next_item = validated
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_suffix(f"{target.suffix}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as handle:
            yaml.safe_dump(item_to_payload(next_item), handle, sort_keys=False,
                           allow_unicode=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    return target
def _person_payload(person: ResolvedPerson) -> dict[str, str]: return {"entity_id": person.entity_id, "display_name": person.display_name}
def _person_from_payload(payload: object, name: str) -> ResolvedPerson:
    raw = _mapping(payload, name)
    return ResolvedPerson(_str(raw.get("entity_id"), f"{name}.entity_id"),
                          _str(raw.get("display_name"), f"{name}.display_name"))
def resolved_item_to_payload(item: ResolvedItem) -> dict[str, Any]:
    return {
        "item": item_to_payload(item.item),
        "placement": {"section_id": item.placement.section_id,
                      "issue": item.placement.issue},
        "owner": _person_payload(item.owner),
        "contact": None if item.contact is None else
                   _person_payload(item.contact),
        "help_contact": (None if item.help_contact is None else
                         _person_payload(item.help_contact)),
        "references": dict(item.references),
        "issue_references": {
            ref: _person_payload(person)
            for ref, person in item.issue_references.items()
        },
    }
def resolved_item_from_payload(payload: Mapping[str, Any]) -> ResolvedItem:
    raw = _mapping(dict(payload), "resolved item")
    placement = _mapping(raw.get("placement"), "resolved item.placement")
    contact = raw.get("contact")
    help_contact = raw.get("help_contact")
    return ResolvedItem(
        item_from_payload(_mapping(raw.get("item"), "resolved item.item")),
        Placement(_id(placement.get("section_id"), _LOCAL_ID, "section id"),
                  _int(placement.get("issue"), "placement.issue")),
        _person_from_payload(raw.get("owner"), "resolved item.owner"),
        None if contact is None else
        _person_from_payload(contact, "resolved item.contact"),
        None if help_contact is None else
        _person_from_payload(help_contact, "resolved item.help_contact"),
        _string_map(raw.get("references"), "resolved item.references"),
        {
            _str(ref, "resolved item.issue reference key"):
            _person_from_payload(person, "resolved item.issue reference")
            for ref, person in _mapping(
                raw.get("issue_references") or {},
                "resolved item.issue_references",
            ).items()
        },
    )
