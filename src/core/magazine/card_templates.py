from __future__ import annotations

import re
from html import escape
from typing import Any

from .models import validate_stat_capacity, validate_stat_type_class, validate_url


def text(value: object) -> str:
    return escape(str(value), quote=False).replace("\u00a0", "&nbsp;")


def attr(value: object) -> str:
    return escape(str(value), quote=True)


def color(issue: Any, name: str, fallback: str | None = None) -> str:
    palette = issue.edition.palette
    if name.startswith("#"):
        return name
    if name in getattr(palette, "groups", {}):
        return palette.groups[name]
    return getattr(palette, name, None) or fallback or palette.accent


def style(**values: object) -> str:
    return "".join(f"{key.replace('_', '-')}:{value};" for key, value in values.items() if value is not None)


def span(value: str, size: str | None = None, css: str | None = None) -> str:
    attrs = (f' class="{attr(size)}"' if size else "") + (f' style="{attr(css)}"' if css else "")
    return f"<span{attrs}>{value}</span>"


def p(value: str, css: str | None = None) -> str:
    return f'<p{f" style={chr(34)}{attr(css)}{chr(34)}" if css else ""}>{value}</p>'


def link(issue: Any, label: str, url: str, *, strong: bool = True, fragment: bool = False, allow_http: bool = False) -> str:
    validate_url(url, fragment=fragment, allow_http=allow_http)
    label = resolved(issue, label, None, escaped=False)
    label = label.rstrip()
    if strong and not label.endswith("›"):
        label += "\u00a0›"
    value = f"<strong>{text(label)}</strong>" if strong else text(label)
    target = ' target="_blank" rel="noopener noreferrer"' if url.startswith(("https://", "http://")) else ""
    return f'<a href="{attr(url)}"{target} style="{attr(style(color=color(issue, "accent"), text_decoration="none"))}">{value}</a>'


def inline_links(issue: Any, value: str, actions: tuple[Any, ...], *, strong: bool = False) -> str:
    for action in actions:
        label = resolved(issue, action.label, None, escaped=False)
        match = next((candidate for candidate in (label, action.label, text(label)) if candidate in value), None)
        if match:
            chunks = value.split(match)
            return link(issue, label, action.url, strong=strong, fragment=False).join(
                inline_links(issue, chunk, tuple(other for other in actions if other is not action), strong=strong)
                for chunk in chunks
            )
    return text(value)


def cell(value: str = "", *, bg: str | None = None, pad: str | None = None,
         cs: int = 1, rs: int = 1, h: int | None = None, deco: bool = False) -> str:
    attrs = (' align="center"' if deco else "") + (f' colspan="{cs}"' if cs > 1 else "") + (f' rowspan="{rs}"' if rs > 1 else "")
    css = style(min_width=("6px" if rs > 1 else "1px") if deco else None,
                background_color=bg, border_style="none", border_width="0",
                padding=pad if pad is not None else ("0 !important" if deco else None),
                height=f"{h}px" if h else None, font_size="1px" if deco else None,
                line_height="1px" if deco else None, vertical_align="top" if not deco else None)
    return f'<td{attrs} style="{attr(css)}">{value}</td>'


def edge(issue: Any, *, bg: str | None = None, cs: int = 1, rs: int = 1, h: int | None = None) -> str:
    return cell(bg=bg or color(issue, "line", color(issue, "text_secondary")), cs=cs, rs=rs, h=(h or 1) if rs == 1 else h, deco=True)


def gap(cs: int, h: int = 14) -> str:
    return cell(cs=cs, h=h or None, deco=True)


def table(rows: list[str], widths: tuple[str, ...]) -> str:
    cols = "".join(f'<col style="{attr("width:" + width + ";")}">' for width in widths)
    return (f'<figure class="table canvasRteResponsiveTable" title="Table" style="width:100%;overflow:hidden;">'
            f'<table style="{style(border_style="none", border_width="0")}"><colgroup>{cols}</colgroup>'
            f'<tbody>{"".join(rows)}</tbody></table></figure>')


def row(value: str) -> str:
    return f'<tr style="{style(border_style="none", border_width="0")}">{value}</tr>'


def body(issue: Any, value: str) -> str:
    return span(value, "fontSizeMediumPlus")


def stat(issue: Any, value: str, caption: str, *, featured: bool = False) -> str:
    size = "fontSizeXxLargePlus"
    if featured and getattr(getattr(issue.edition, "typography", None), "featured_stat", None):
        size = validate_stat_type_class(issue.edition.typography.featured_stat)
    return (span(span(f'<strong class="{attr(size)}">{text(value)}</strong>', css=style(color=color(issue, "stat", color(issue, "accent")))), size)
            + "<br>" + span(span(text(caption), css=style(color=color(issue, "ink", color(issue, "text_primary")))), "fontSizeMedium"))


def marker(issue: Any, group: Any) -> str:
    return p(span(span("■", css=style(color=color(issue, group.id))) + "&nbsp;" +
                  span(resolved(issue, getattr(group, "story_label", None) or group.label, None), css=style(color=color(issue, "text_secondary"))), "fontSizeMedium"))


def resolved(issue: Any, value: str | None, item: Any, *, escaped: bool = True) -> str:
    if value is None:
        return ""
    if item is None:
        for ref, person in getattr(issue, "registry_slice", {}).items():
            if ref.startswith("person:"):
                value = value.replace("{{" + ref + "}}", person.display_name)
        return text(value) if escaped else value
    from src.core.magazine.primitives import resolve_item_plain_text
    value = resolve_item_plain_text(value, item, issue.edition.evidence_labels, show_evidence=False)
    for ref, person in getattr(issue, "registry_slice", {}).items():
        if ref.startswith("person:"):
            value = value.replace("{{" + ref + "}}", person.display_name)
    return text(value) if escaped else value


def replace_action(action: Any, label: str) -> Any:
    from dataclasses import replace
    return replace(action, label=label)


def group(issue: Any, item: Any) -> Any:
    return next((value for value in issue.edition.groups if value.id == item.group), None)


def heading(issue: Any, section: Any) -> str:
    show = getattr(section, "show_heading", None)
    if show is False or (show is None and section.primitive == "featured_single"):
        return ""
    return (f"<h2>{resolved(issue, section.title, None)}</h2>" +
            p(span(span(resolved(issue, section.subtitle, None), css=style(color=color(issue, "text_secondary"))), "fontSizeMedium"), "margin-bottom:10px;"))


def item_heading(issue: Any, item: Any) -> str:
    return f"<h4>{resolved(issue, item.title, next((value for value in issue.items if value.item.id == item.id), None))}</h4>"


def status(issue: Any, resolved_item: Any) -> str:
    item = resolved_item.item
    if getattr(item, "status_line", None):
        value = resolved(issue, item.status_line, resolved_item)
    elif getattr(item, "status", None):
        value = resolved(issue, item.status.text, resolved_item)
    else:
        return ""
    tone = getattr(getattr(item, "status", None), "tone", "green")
    pair = issue.edition.palette.status_tones.get(tone, issue.edition.palette.status_tones["green"])
    owner = getattr(getattr(item, "status", None), "note", None)
    if owner:
        owner = resolved(issue, owner, resolved_item, escaped=False)
    else:
        owner = resolved_item.owner.display_name
        if getattr(item, "team", None):
            owner += ", " + resolved(issue, item.team, resolved_item, escaped=False)
    return p(span(span("<strong>&nbsp;●&nbsp;" + value + "&nbsp;</strong>", css=style(background_color=pair[0], color=pair[1])) +
                  "&nbsp;&nbsp;" + span(text(owner), css=style(color=color(issue, "text_secondary"))), "fontSizeMedium"))


def action(issue: Any, resolved_item: Any, action: Any, *, strong: bool = True, fragment: bool = False) -> str:
    if action is None:
        return ""
    from src.core.magazine.primitives import resolve_item_plain_text
    label = resolve_item_plain_text(action.label, resolved_item, issue.edition.evidence_labels, show_evidence=False)
    return link(issue, label, action.url, strong=strong, fragment=fragment,
                allow_http=getattr(action, "allow_http", False))


def contact(issue: Any, resolved_item: Any) -> str:
    item = resolved_item.item
    if not getattr(item, "contact", None):
        return ""
    name = resolved_item.contact.display_name if resolved_item.contact else item.contact.person
    if getattr(item.contact, "url", None):
        name = link(issue, name, item.contact.url, strong=False, fragment=False)
    elif getattr(item, "cta", None) and item.cta.url.startswith("https://teams.microsoft.com/"):
        name = link(issue, name, item.cta.url, strong=False, allow_http=item.cta.allow_http)
    else:
        name = text(name)
    label = item.contact.label or getattr(issue.edition, "ui_labels", {}).get("contact", "Contact:")
    suffix = ""
    if label.casefold().endswith(" contact"):
        label, suffix = label[:-8], " contact"
    elif label.endswith(":") and (getattr(item.contact, "url", None) or
                                  getattr(getattr(item, "cta", None), "url", "").startswith("https://teams.microsoft.com/")):
        suffix = " contact"
    return p(body(issue, span(f"<strong>{resolved(issue, label, resolved_item)}</strong>{suffix} {name}.", css=style(color=color(issue, "text_primary")))), "margin-bottom:0;")


def facts(issue: Any, resolved_item: Any) -> list[Any]:
    item = resolved_item.item
    ids = getattr(item, "stat_pair", ()) or getattr(item, "headline", ())
    if getattr(item, "stat_pair", ()):
        validate_stat_pair(item, next((s for s in issue.edition.sections if s.id == resolved_item.placement.section_id), None))
    return [fact for key in ids for fact in getattr(item, "facts", ()) if fact.id == key]


def validate_stat_pair(item: Any, section: Any) -> None:
    ids = getattr(item, "stat_pair", ())
    if not ids:
        return
    facts = {fact.id for fact in getattr(item, "facts", ())}
    if len(ids) != len(set(ids)) or set(ids) - facts:
        raise ValueError(f"{item.id}: stat_pair contains unknown or duplicate fact IDs.")
    maximum = getattr(section, "headline_max", None)
    validate_stat_capacity(section, len(ids))
    if maximum is not None and len(ids) != maximum:
        raise ValueError(f"{item.id}: stat_pair must contain exactly {maximum} fact IDs.")


def fact_html(issue: Any, resolved_item: Any, fact: Any, *, featured: bool = False) -> str:
    from src.core.magazine.primitives import resolve_item_plain_text
    caption = resolve_item_plain_text(fact.caption, resolved_item, issue.edition.evidence_labels, show_evidence=False)
    value = stat(issue, fact.display, caption, featured=featured)
    size = getattr(resolved_item.item, "stat_size", None)
    if size and not featured:
        value = value.replace("fontSizeXxLargePlus", attr(validate_stat_type_class(size)))
    return value


def featured(issue: Any, section: Any, placed: tuple[Any, ...]) -> str:
    if not placed:
        return ""
    resolved_item = placed[0]
    item = resolved_item.item
    band = color(issue, getattr(section, "color", None) or "rail")
    card = color(issue, "card", color(issue, "surface"))
    items = facts(issue, resolved_item)
    stats = [p(fact_html(issue, resolved_item, fact, featured=True), "margin-bottom:0;") if index < len(items) else ""
             for index, fact in enumerate(items)]
    stats += [""] * (2 - len(stats))
    title = resolved(issue, item.title, resolved_item)
    eyebrow = resolved(issue, getattr(item, "eyebrow", None), resolved_item)
    if not eyebrow:
        eyebrow = text(resolved(issue, section.title, None, escaped=False).upper())
    group_value = group(issue, item)
    if group_value and "&nbsp;&nbsp;·&nbsp;&nbsp;" not in eyebrow:
        eyebrow += "&nbsp;&nbsp;·&nbsp;&nbsp;" + text(resolved(issue, group_value.label, None, escaped=False).upper())
    head = p(span("<strong>" + span(eyebrow, css=style(color=card)) + "</strong>", "fontSizeSmall"))
    head += f'<h3>{span(title, css=style(color=card))}</h3>'
    rows = [row(edge(issue, bg=band, rs=9) + cell(head, bg=band, pad="16px 24px 6px", cs=5) + edge(issue)),
            row(gap(5, 16) + edge(issue)),
            row(cell(bg=card, deco=True) + (cell(stats[0], bg=card, pad="4px 18px 0") if stats[0] else cell(bg=card, deco=True)) + cell(bg=card, deco=True) +
                (cell(stats[1], bg=card, pad="4px 18px 0") if stats[1] else cell(bg=card, deco=True)) + cell(bg=card, deco=True) + edge(issue)),
            (row(cell(status(issue, resolved_item) + (p(body(issue, action(issue, resolved_item, getattr(item, "cta", None))), "margin-bottom:0;") if getattr(item, "cta", None) else ""), bg=card, pad="16px 24px 0", cs=5) + edge(issue)) if getattr(item, "status_line", None) or getattr(item, "status", None) or getattr(item, "cta", None) else ""),
            row(gap(5, 12) + edge(issue)),
            row(cell(bg=card, deco=True) + edge(issue, bg=color(issue, "before", color(issue, "text_secondary")), h=4) +
                cell(bg=card, deco=True) + edge(issue, bg=color(issue, "after", color(issue, "accent")), h=4) + cell(bg=card, deco=True) + edge(issue))]
    for key, label, tone in (("started_as", "started_as", "before"), ("today", "today", "after")):
        value = getattr(item, key, None) or item.kind_fields.get("before" if key == "started_as" else "after")
        if key == "started_as":
            left = (p(span(span("<strong>&nbsp;&nbsp;" + text(getattr(issue.edition, "ui_labels", {}).get(label, label.upper().replace("_", " "))) + "&nbsp;&nbsp;</strong>", css=style(background_color=color(issue, "text_secondary"), color=card)), "fontSizeSmall"), "margin:0 0 8px 0;") +
                    p(body(issue, resolved(issue, value, resolved_item)), "margin-bottom:0;"))
        else:
            right = (p(span(span("<strong>&nbsp;&nbsp;" + text(getattr(issue.edition, "ui_labels", {}).get(label, label.upper())) + "&nbsp;&nbsp;</strong>", css=style(background_color=color(issue, tone, color(issue, "accent")), color=card)), "fontSizeSmall"), "margin:0 0 8px 0;") +
                     p(body(issue, resolved(issue, value, resolved_item)), "margin-bottom:0;"))
    rows.append(row(cell(bg=card, deco=True) + cell(left, bg=card, pad="12px 18px 4px") + cell(bg=card, deco=True) +
                    cell(right, bg=card, pad="12px 18px 4px") + cell(bg=card, deco=True) + edge(issue)))
    content = ""
    for key, default in (("how_it_works", "How it works."), ("try_it", "Try it.")):
        value = getattr(item, key, None) or item.kind_fields.get(key)
        if value:
            label = resolved(issue, getattr(issue.edition, "ui_labels", {}).get(key, default), None)
            content += p(body(issue, f"<strong>{label}</strong> {resolved(issue, value, resolved_item)}"))
    links = getattr(item, "footer_links", ())
    if links:
        content += p(body(issue, "&nbsp;&nbsp;·&nbsp;&nbsp;".join(action(issue, resolved_item, value, fragment=True) for value in links)), "margin-bottom:0;")
    if content:
        rows.append(row(cell(content, bg=card, pad="14px 24px 16px", cs=5) + edge(issue)))
    rows.append(row(edge(issue, cs=6)))
    return table(rows, ("1%", "2%", "46%", "2%", "46.85%", "2%", "0.15%"))


def grid(issue: Any, section: Any, placed: tuple[Any, ...]) -> str:
    if not placed:
        return ""
    card = color(issue, "card", color(issue, "surface"))
    rows: list[str] = []
    for index, resolved_item in enumerate(placed):
        item = resolved_item.item
        rail = color(issue, item.group) if item.group in getattr(issue.edition.palette, "groups", {}) else color(issue, getattr(section, "color", None) or "accent")
        stats = facts(issue, resolved_item)
        stat_html = p(fact_html(issue, resolved_item, stats[0]), "margin-bottom:0;" if not group(issue, item) else None) if stats else ""
        group_value = group(issue, item)
        if group_value:
            stat_html += p(marker(issue, group_value)[3:-4], "margin-bottom:0;")
        right = item_heading(issue, item)
        if getattr(item, "summary", None):
            right += p(body(issue, resolved(issue, item.summary, resolved_item)))
        right += status(issue, resolved_item)
        if getattr(item, "cta", None) and not (getattr(item, "contact", None) and item.cta.url.startswith("https://teams.microsoft.com/")):
            right += p(body(issue, action(issue, resolved_item, item.cta)), "margin-bottom:0;")
        right += contact(issue, resolved_item)
        right = re.sub(r'<p style="margin-bottom:0;">(.*?)</p><p style="margin-bottom:0;">', r'<p>\1</p><p style="margin-bottom:0;">', right)
        rows.extend((row(edge(issue, bg=rail, rs=3) + edge(issue, cs=3)),
                     row(cell(stat_html, bg=card, pad="14px 8px 12px 20px") + cell(right, bg=card, pad="14px 22px 12px 12px") + edge(issue)),
                     row(edge(issue, cs=3))))
        if index < len(placed) - 1:
            rows.append(row(gap(4)))
    return table(rows, ("1%", "29%", "69.85%", "0.15%"))


def tiles(issue: Any) -> str:
    values = getattr(issue.plan, "tiles", ())
    if not values:
        return ""
    title = resolved(issue, getattr(issue.edition, "ui_labels", {}).get("at_a_glance", "At a glance"), None)
    rows: list[str] = []
    for index in range(0, len(values), 2):
        pair = values[index:index + 2]
        frames = []
        for tile in pair:
            target = next(value for value in issue.items if value.item.id == tile.item_id)
            fact = next(value for value in getattr(target.item, "facts", ()) if value.id == tile.fact_id)
            rail = color(issue, target.item.group)
            if tile.anchor_to == "section":
                section = next(value for value in issue.edition.sections if value.id == target.placement.section_id)
                anchor = anchor_slug(section.title)
            else:
                anchor = anchor_slug(getattr(target.item, "title", target.item.id))
            validate_url("#" + anchor, fragment=True)
            value = p(span(span(f'<strong class="fontSizeXLargePlus" style="font-weight:700;">{text(fact.display)}</strong>', css=style(color=color(issue, "stat", color(issue, "accent")))), "fontSizeXLargePlus") +
                      "<br>" + f'<a href="{attr("#" + anchor)}" style="{attr(style(color=color(issue, "ink", color(issue, "text_primary")), text_decoration="none"))}">{span(resolved(issue, tile.caption, target) + "&nbsp;›", "fontSizeMedium")}</a>', "margin-bottom:0;")
            frames.append((rail, value))
        for frame_index in range(3):
            parts = []
            for rail, value in frames:
                if frame_index == 0:
                    parts.append(edge(issue, bg=rail, rs=3) + edge(issue, cs=2))
                elif frame_index == 1:
                    parts.append(cell(value, bg=color(issue, "card", color(issue, "surface")), pad="10px 16px 10px") + edge(issue))
                else:
                    parts.append(edge(issue, cs=2))
            rows.append(row(gap(1, 0).join(parts)))
        if index + 2 < len(values):
            rows.append(row(gap(7, 12)))
    return f'<h2 style="margin-bottom:10px;">{title}</h2>' + table(rows, ("1%", "47.35%", "0.15%", "2%", "1%", "47.35%", "0.15%"))


def steps(issue: Any, section: Any, placed: tuple[Any, ...]) -> str:
    if not placed:
        return ""
    resolved_item = placed[0]
    item = resolved_item.item
    card = color(issue, "card", color(issue, "surface"))
    rail = color(issue, item.group) if item.group in getattr(issue.edition.palette, "groups", {}) else color(issue, getattr(section, "color", None) or "accent")
    group_value = group(issue, item)
    main = (marker(issue, group_value) if group_value else "") + item_heading(issue, item)
    main += p(body(issue, resolved(issue, item.summary, resolved_item)))
    main += p(body(issue, "<br>".join(f'<strong>{span(str(index), css=style(color=color(issue, "accent")))}</strong>&nbsp;&nbsp;&nbsp;{resolved(issue, value, resolved_item)}' for index, value in enumerate(item.steps, 1))), "margin-bottom:0;")
    help_html = ""
    if getattr(item, "help", None):
        label = resolved(issue, getattr(issue.edition, "ui_labels", {}).get("get_help", "Get help"), None)
        actions = tuple(replace_action(action, resolved(issue, action.label, resolved_item, escaped=False)) for action in getattr(item.help, "links", ()))
        help_text = resolved(issue, item.help.text, resolved_item, escaped=False)
        help_text = inline_links(issue, help_text, actions)
        if resolved_item.help_contact:
            name = text(resolved_item.help_contact.display_name)
            if name not in help_text:
                help_text += "<br>Contact: " + name
        help_text = help_text.replace(" Contact:", "<br>Contact:")
        help_html = p(body(issue, f'<strong>{span(label, css=style(color=rail))}</strong><br>' + span(help_text, css=style(color=color(issue, "text_secondary")))))
        if getattr(item, "cta", None):
            help_html += p(body(issue, action(issue, resolved_item, item.cta)), "margin-bottom:0;")
    rows = [row(edge(issue, bg=rail, rs=5 if help_html else 3) + edge(issue, cs=2)),
            row(cell(main, bg=card, pad="14px 22px 12px") + edge(issue)), row(edge(issue, cs=2))]
    if help_html:
        rows.extend((row(cell(help_html, bg=card, pad="12px 22px 12px") + edge(issue)), row(edge(issue, cs=2))))
    output = table(rows, ("1%", "98.85%", "0.15%"))
    plugs = getattr(issue.plan, "article_plugs", ())
    if plugs:
        label = resolved(issue, getattr(issue.edition, "ui_labels", {}).get("article_plugs", "More to steal"), None)
        output += p(span("<strong>" + label + "</strong>", "fontSizeMediumPlus"), "margin:20px 0 8px 0;")
        frames = []
        for plug in plugs:
            value = p(body(issue, link(issue, resolved(issue, plug.label, None, escaped=False), plug.url, fragment=False)))
            actions = tuple(replace_action(action, resolved(issue, action.label, None, escaped=False)) for action in getattr(plug, "links", ()))
            description = inline_links(issue, resolved(issue, plug.description, None, escaped=False), actions, strong=True)
            for extra in getattr(plug, "links", ()):
                if resolved(issue, extra.label, None, escaped=False) not in resolved(issue, plug.description, None, escaped=False):
                    description += " " + link(issue, resolved(issue, extra.label, None, escaped=False), extra.url, fragment=False)
            value += p(span(span(description, css=style(color=color(issue, "ink", color(issue, "text_primary")))), "fontSizeMedium"), "margin-bottom:0;")
            frames.append((color(issue, "accent"), value))
        plug_rows = []
        for kind in range(3):
            parts = []
            for rail_color, value in frames:
                if kind == 0:
                    parts.append(edge(issue, bg=rail_color, rs=3) + edge(issue, cs=2))
                elif kind == 1:
                    parts.append(cell(value, bg=card, pad="14px 20px 16px") + edge(issue))
                else:
                    parts.append(edge(issue, cs=2))
            plug_rows.append(row(gap(1, 0).join(parts)))
        output += table(plug_rows, ("1%", "47.35%", "0.15%", "2%", "1%", "47.35%", "0.15%"))
    return output


def rows(issue: Any, section: Any, placed: tuple[Any, ...]) -> str:
    values = []
    for resolved_item in placed:
        item = resolved_item.item
        label = resolved(issue, item.row_label or "", resolved_item, escaped=False)
        value = resolved(issue, item.summary, resolved_item)
        if getattr(item, "cta", None):
            action_label = resolved(issue, item.cta.label, resolved_item)
            if action_label in value:
                value = value.replace(action_label, action(issue, resolved_item, item.cta, strong=False))
            else:
                value += " " + action(issue, resolved_item, item.cta)
        values.append((label, value))
    for line in getattr(issue.edition, "static_lines", ()):
        if line.section == section.id:
            value = resolved(issue, line.text, None)
            if line.url:
                value = link(issue, line.text, line.url, strong=False, fragment=False)
            values.append((resolved(issue, line.label, None, escaped=False), value))
    if not values:
        return ""
    card = color(issue, "card", color(issue, "surface"))
    parts = []
    for label, value in values:
        rail = color(issue, getattr(section, "color", None) or "accent")
        content = p(span("<strong>" + span(text(label.upper()), css=style(color=color(issue, "text_secondary"))) + "</strong>", "fontSizeSmall"), "margin-bottom:4px;")
        content += p(body(issue, value), "margin-bottom:0;")
        parts.append((rail, content))
    output = []
    for kind in range(3):
        frame = []
        for rail, content in parts:
            if kind == 0:
                frame.append(edge(issue, bg=rail, rs=3) + edge(issue, cs=2))
            elif kind == 1:
                frame.append(cell(content, bg=card, pad="10px 16px 10px") + edge(issue))
            else:
                frame.append(edge(issue, cs=2))
        output.append(row(gap(1, 0).join(frame)))
    widths = ("1%", "30.85%", "0.15%", "2%", "1%", "30.85%", "0.15%", "2%", "1%", "30.85%", "0.15%")
    return table(output, widths[:len(parts) * 4 - 1])


def about(issue: Any, section: Any) -> str:
    band = color(issue, getattr(section, "color", None) or "rail")
    card = color(issue, "card", color(issue, "surface"))
    labels = getattr(issue.edition, "ui_labels", {})
    output = p(body(issue, resolved(issue, issue.edition.about_intro, None) + " "))
    header = cell(bg=band, deco=True)
    for label in (labels.get("area", "Area"), labels.get("people", "People"), labels.get("latest", "Latest")):
        header += cell(span("<strong>" + span(resolved(issue, label, None), css=style(color=card)) + "</strong>", "fontSizeMedium"), bg=band, pad="8px 14px").replace("vertical-align:top;", "")
    header += cell(bg=band, deco=True)
    rows = [row(header)]
    for index, group_value in enumerate(issue.edition.groups):
        bg = color(issue, "tint", card) if index % 2 else card
        def td(value: str, bg: str = bg) -> str:
            return cell(span(value, "fontSizeMedium"), bg=bg, pad="10px 14px") if value else cell(bg=bg, deco=True)
        area = span("■", css=style(color=color(issue, group_value.id))) + "&nbsp;<strong>" + resolved(issue, group_value.label, None) + "</strong><br>" + span(resolved(issue, group_value.members_label, None), css=style(color=color(issue, "text_secondary")))
        people = ", ".join(("/" if len(group_value.people) > 1 else ", ").join(
            issue.registry_slice[ref].display_name for ref in people_group)
            for people_group in group_value.people)
        if getattr(group_value, "people_display", None):
            from src.core.magazine.primitives import _replace_edition_references
            people = _replace_edition_references(group_value.people_display, issue.registry_slice)
        else:
            people = text(people)
        latest = ""
        item_id = getattr(issue.plan, "about_latest", {}).get(group_value.id)
        if item_id:
            resolved_item = next((value for value in issue.items if value.item.id == item_id), None)
            if resolved_item:
                latest = resolved(issue, getattr(resolved_item.item, "summary", None), resolved_item)
                if getattr(resolved_item.item, "cta", None):
                    latest += " " + action(issue, resolved_item, resolved_item.item.cta)
        if group_value.link and getattr(group_value.link, "label", None):
            if latest:
                latest += " "
            latest += link(issue, group_value.link.label, group_value.link.url)
        if not latest and group_value.link:
            latest = link(issue, group_value.link.label, group_value.link.url)
        rows.extend((row(edge(issue) + td(area) + td(people) + td(latest) + edge(issue)), row(edge(issue, cs=5))))
    return output + table(rows, ("0.15%", "26%", "26%", "47.7%", "0.15%"))


def closing(issue: Any) -> str:
    value = getattr(issue.plan, "closing", None)
    if value is None:
        return ""
    return (f"<h3>{resolved(issue, value.title, None)}</h3>" +
            p(body(issue, resolved(issue, value.text, None) + " " + link(issue, resolved(issue, value.link.label, None, escaped=False), value.link.url))) +
            p(body(issue, span(resolved(issue, value.forward, None), css=style(color=color(issue, "ink", color(issue, "text_primary")))))))


def anchor_slug(value: str) -> str:
    if re.search(r"[^A-Za-z0-9 ,:-]", value):
        raise ValueError("Unsupported heading character for anchor_to item; use section.")
    return value.casefold().replace(":", "").replace(" ", "-")
