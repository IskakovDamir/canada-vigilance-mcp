"""The ``source`` block that every tool response carries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

EXTRACT_PAGE = (
    "https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/"
    "canada-vigilance-online-database-data-extract.html"
)
CAVEAT_URL = (
    "https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/"
    "medeffect-canada-caveat-privacy-statement-interpretation-data-extract-vigilance-adverse-reaction-online-database.html"
)
# People who start the server with uvx have no `canada-vigilance-mcp` command on their PATH, so every message that
# asks for a build names both ways of running it.
BUILD_COMMAND = "`uvx canada-vigilance-mcp build` (or `canada-vigilance-mcp build` after `pip install`)"
LICENCE = (
    "Open Government Licence - Canada (https://open.canada.ca/en/open-government-licence-canada). "
    "Contains information licensed under the Open Government Licence - Canada."
)
CAVEAT = (
    "Health Canada's caveat, in short: each report is the suspicion, opinion or observation of the person who made "
    "it and does not establish that the product caused the reaction. Adverse reactions are under-reported, and "
    "neither the number of reactions that occurred nor the number of patients exposed is known, so report counts "
    "must not be used to determine the incidence of a reaction or to estimate the risk of a product, and numerical "
    "comparisons should not be made between reactions associated with different health products. The database "
    "holds only a small share of reports about vaccines, most of which go to the Canadian Adverse Events Following "
    f"Immunization Surveillance System. Full text: {CAVEAT_URL}"
)


def citation_date(iso: str) -> str:
    """Format an ISO timestamp as a date for the citation, for example "8 December 2026"."""
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return f"{moment.day} {moment.strftime('%B %Y')}"


def source_block(meta: dict[str, Any], freshness: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build the ``source`` block from the database metadata and the last check for a newer extract."""
    newer: bool | None = None
    if freshness and freshness.get("remote_last_modified") and meta.get("source_last_modified"):
        newer = freshness["remote_last_modified"] != meta["source_last_modified"]
    data_to = meta.get("extract_date")
    # A database built with `build --from-file` has no download date. Its citation gives the date of the build and
    # says where the data came from, so that it reads the same on every day.
    if meta.get("downloaded_at"):
        accessed = f"Accessed {citation_date(meta['downloaded_at'])}."
    elif meta.get("built_at"):
        accessed = f"Database built from a local file on {citation_date(meta['built_at'])}."
    else:
        accessed = "Database built from a local file."
    block: dict[str, Any] = {
        "publisher": "Health Canada",
        "dataset": "Canada Vigilance Adverse Reaction Online Database, data extract",
        "extract": meta.get("extract_name"),
        "data_to": data_to,
        "extract_published": meta.get("source_last_modified"),
        "downloaded_at": meta.get("downloaded_at"),
        "database_built_at": meta.get("built_at"),
        "page_url": EXTRACT_PAGE,
        "citation": (
            f"Health Canada. Canada Vigilance Adverse Reaction Online Database, data extract with data to {data_to}. "
            f"Ottawa: Health Canada. {accessed} {EXTRACT_PAGE}"
        ),
        "licence": LICENCE,
        "caveat": CAVEAT,
    }
    if not meta.get("downloaded_at"):
        block["built_from"] = (
            "A local file given to `build --from-file`. The server did not download it, so the date of the download "
            "and the date Health Canada published it are not recorded."
        )
    if newer is not None:
        block["newer_extract_available"] = newer
        if newer:
            block["note"] = (
                f"Health Canada has published a newer extract ({freshness['remote_last_modified']}). "  # type: ignore[index]
                f"Run {BUILD_COMMAND} to update the local database."
            )
    return block
