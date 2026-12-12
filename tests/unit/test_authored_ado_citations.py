from __future__ import annotations

from types import SimpleNamespace

from src.core.authored_ado_citations import (
    augment_workstream_ado_citations,
    build_authored_ado_citations,
    collect_pinned_work_item_ids,
    merge_citations,
)
from src.core.models import AttributionTier, ReviewState, RiskLevel, WorkItem
from src.core.view_models import Citation, WorkstreamData


def _item(work_item_id: int, title: str = "Synthetic work item") -> WorkItem:
    return WorkItem(
        id=work_item_id,
        type="Task",
        title=title,
        state="Active",
        assigned_to="Synthetic Owner",
        assigned_to_email=None,
        area_path="Synthetic\\Area",
        iteration_path="Synthetic\\Iteration",
        target_date=None,
        risk_level=RiskLevel.MEDIUM,
        tags=[],
        custom_fields={},
    )


def test_build_authored_ado_citations_accepts_matching_markdown_and_html_links() -> None:
    citations = build_authored_ado_citations(
        (
            "Markdown [ADO 101](https://dev.azure.com/contoso/Fabrikam/_workitems/edit/101). "
            '<a href="https://dev.azure.com/contoso/Fabrikam/_workitems/edit/202">HTML link</a>.'
        ),
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: _item(101, "Markdown item"), 202: _item(202, "HTML item")},
    )

    assert [(citation.work_item_id, citation.title) for citation in citations] == [
        (101, "Markdown item"),
        (202, "HTML item"),
    ]
    assert all(citation.tier == AttributionTier.TIER2 for citation in citations)


def test_build_authored_ado_citations_rejects_wrong_binding_and_unpinned_id() -> None:
    citations = build_authored_ado_citations(
        (
            "https://dev.azure.com/other/Fabrikam/_workitems/edit/101 "
            "https://dev.azure.com/contoso/OtherProject/_workitems/edit/101 "
            "https://dev.azure.com/contoso/Fabrikam/_workitems/edit/303"
        ),
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: _item(101)},
    )

    assert citations == ()


def test_build_authored_ado_citations_rejects_sharepoint_and_non_work_item_links() -> None:
    citations = build_authored_ado_citations(
        (
            "[Document](https://contoso.sharepoint.com/teams/Fabrikam/document) "
            "https://dev.azure.com/contoso/Fabrikam/_queries/query/101"
        ),
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: _item(101)},
    )

    assert citations == ()


def test_build_authored_ado_citations_deduplicates_by_work_item_id() -> None:
    citations = build_authored_ado_citations(
        (
            "[First](https://dev.azure.com/contoso/Fabrikam/_workitems/edit/101) "
            '<a href="https://dev.azure.com/contoso/Fabrikam/_workitems/edit/101">Second</a>'
        ),
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: _item(101)},
    )

    assert [citation.work_item_id for citation in citations] == [101]


def test_collect_pinned_work_item_ids_unions_gather_and_fact_store_membership() -> None:
    manifest = SimpleNamespace(
        query_results=(
            SimpleNamespace(membership_ids=("101", "202", "not-an-id")),
            SimpleNamespace(membership_ids=("303",)),
        )
    )
    fact_snapshot = SimpleNamespace(
        facts=(
            SimpleNamespace(
                entity_refs=("workitem:404", "unrelated"),
                payload={
                    "work_item_id": 505,
                    "linked_work_item_ids": [606, "707"],
                },
            ),
        )
    )

    assert collect_pinned_work_item_ids(
        gather_run_manifest=manifest,
        fact_snapshot=fact_snapshot,
    ) == frozenset({101, 202, 303, 404, 505, 606, 707})


def test_augment_workstream_ado_citations_preserves_existing_evidence() -> None:
    query_citation = Citation(
        work_item_id=None,
        title="Synthetic query",
        ado_url="https://dev.azure.com/contoso/Fabrikam/_queries/query/synthetic",
        tier=AttributionTier.TIER2,
        label="ADO query",
    )
    workstream = WorkstreamData(
        section_id="lane",
        title="Synthetic lane",
        blurb="Authored narrative.",
        dependency_cascades=(),
        items=(),
        citations=(query_citation,),
        review_state=ReviewState.PENDING,
    )

    augmented = augment_workstream_ado_citations(
        (workstream,),
        {
            "lane": (
                "Authored source: "
                "[ADO 101](https://dev.azure.com/contoso/Fabrikam/_workitems/edit/101)"
            )
        },
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: _item(101)},
    )

    assert [citation.work_item_id for citation in augmented[0].citations] == [101, None]
    assert augmented[0].citations[1] == query_citation


def test_authored_citation_limit_and_empty_membership_are_fail_closed() -> None:
    pinned_item = _item(101)
    narrative = (
        "[ADO 101](https://dev.azure.com/contoso/Fabrikam/_workitems/edit/101)"
    )
    citation = build_authored_ado_citations(
        narrative,
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: pinned_item},
        limit=6,
    )[0]

    assert build_authored_ado_citations(
        narrative,
        organization="contoso",
        project="Fabrikam",
        pinned_items={101: pinned_item},
        limit=0,
    ) == ()
    assert augment_workstream_ado_citations(
        (),
        {},
        organization="contoso",
        project="Fabrikam",
        pinned_items={},
    ) == ()
    assert merge_citations((citation,), (citation,), limit=1) == (citation,)
