"""One report in full, and the state of the local database."""

from __future__ import annotations

import re
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp._database import current_meta, database_path, freshness, get_manager
from canada_vigilance_mcp._source import source_block
from canada_vigilance_mcp.mcp import READ_ONLY, mcp
from canada_vigilance_mcp.tools._common import database, flag, source

FLAGS = (
    ("death", "death"),
    ("life_threatening", "life_threatening"),
    ("hospitalization", "hospitalization"),
    ("disability", "disability"),
    ("congenital_anomaly", "congenital_anomaly"),
    ("other_medically_important", "other_medically_important_condition"),
)


LITERATURE_FLAGS = ("N", "Y")
LITERATURE_FLAG_NOTE = (
    "literature_reference_flag repeats the letter N or Y that the extract's literature reference column holds in "
    "place of a citation. Health Canada's data structure page for the extract (dated 2025-05-29) does not explain "
    "the letters. In the extract with data to 2026-08-31, 3,043 of the 3,045 reports with Y and 128 of the "
    "218,600 reports with N have the report type Published."
)


def _clean(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if v is not None and v != ""}


@mcp.tool(annotations=READ_ONLY)
def get_report(report_number: str) -> dict[str, Any]:
    """Return one Canada Vigilance report: patient, seriousness, products with their roles, reactions and links.

    Parameters
    ----------
    report_number : str
        The adverse reaction report number as Health Canada shows it. It has one of two forms: nine digits, for
        example "000000028", where leading zeros may be left out, or E2B_ and eight digits, for example
        "E2B_02316714". Case does not matter and "E2B-02316714" is read the same way. Digits alone are read as
        the nine-digit form first and as an E2B number if no such report exists.

    Returns
    -------
    dict
        The report, its products (brand name, role, route, dose, indications, active ingredients), its reaction
        terms, linked or duplicate reports, literature references and the source block. `literature_references`
        holds citations. Where the extract gives the letter N or Y in place of a citation, the letter is returned
        as `literature_reference_flag`; Health Canada's description of the extract does not say what it means.
    """
    text = report_number.strip()
    if not text:
        raise ToolError("Give a report number, for example 000000028.")
    db = database()
    connection = db.connection()

    def find(number: str) -> Any:
        return connection.execute("SELECT * FROM v_reports WHERE report_no = ?", (number,)).fetchone()

    upper = text.upper()
    e2b = re.fullmatch(r"(?:E2B[\s_-]*)?(\d{1,8})", upper)
    e2b_number = f"E2B_{e2b.group(1).zfill(8)}" if e2b else None
    twin_note = None
    row = find(upper)
    if row is None and upper.isdigit():
        row = find(upper.zfill(9))
        if row is not None and e2b_number and find(e2b_number) is not None:
            twin_note = (
                f"{text!r} was read as report {row['report_no']}. A different report is numbered {e2b_number}; "
                "give the number with its E2B_ prefix to read that one."
            )
    if row is None and e2b_number:
        row = find(e2b_number)
    if row is None and upper.isdigit():
        row = connection.execute("SELECT * FROM v_reports WHERE report_id = ?", (int(upper),)).fetchone()
    if row is None:
        raise ToolError(
            f"No report numbered {text!r} is in the extract with data to {db.meta().get('extract_date')}. Report "
            "numbers have two forms: nine digits such as 000000028, where the leading zeros may be left out, and "
            "E2B_ followed by eight digits such as E2B_02316714."
        )
    report = dict(row)
    report_id = report["report_id"]
    criteria = {name: flag(report.pop(column)) for column, name in FLAGS}
    drugs = [
        dict(r)
        for r in connection.execute(
            "SELECT * FROM v_report_drug WHERE report_id = ? ORDER BY report_drug_id", (report_id,)
        )
    ]
    indications: dict[int, list[str]] = {}
    for r in connection.execute(
        "SELECT report_drug_id, indication FROM v_report_drug_indication WHERE report_id = ?", (report_id,)
    ):
        if r[1]:
            indications.setdefault(r[0], []).append(r[1])
    products = []
    for drug in drugs:
        ingredients = [
            r[0]
            for r in connection.execute(
                "SELECT DISTINCT active_ingredient_name FROM drug_product_ingredients WHERE drug_product_id = ? ORDER BY 1",
                (drug["drug_product_id"],),
            )
        ]
        entry = _clean({k: v for k, v in drug.items() if k not in ("report_id", "drugname", "drugname_upper")})
        entry = {"brand_name": drug["drugname"], **entry, "active_ingredients": ingredients}
        if drug["report_drug_id"] in indications:
            entry["indications"] = indications[drug["report_drug_id"]]
        products.append(entry)
    reactions = [
        _clean(dict(r))
        for r in connection.execute(
            "SELECT pt AS preferred_term, soc AS system_organ_class, duration, duration_unit, meddra_version "
            "FROM v_reactions WHERE report_id = ? ORDER BY reaction_id",
            (report_id,),
        )
    ]
    links = [
        {"type": r[0], "report_number": r[1]}
        for r in connection.execute(
            "SELECT record_type, report_link_no FROM v_report_links WHERE report_id = ? ORDER BY report_link_id",
            (report_id,),
        )
    ]
    references = [
        r[0]
        for r in connection.execute(
            "SELECT reference FROM literature_reference WHERE report_id = ? ORDER BY seq", (report_id,)
        )
        if r[0]
    ]
    # Most rows of the extract's literature file hold the single letter N or Y in place of a citation.
    literature = [r for r in references if r not in LITERATURE_FLAGS]
    literature_flag = next((r for r in references if r in LITERATURE_FLAGS), None)
    return {
        "report": _clean(report),
        "health_canada_url": f"https://cvp-pcv.hc-sc.gc.ca/arq-rei/report-rapport?id={report['report_no']}&lang=eng",
        "serious_criteria": {k: v for k, v in criteria.items() if v is not None},
        "products": products,
        "reactions": reactions,
        "linked_reports": links,
        "literature_references": literature,
        **({"literature_reference_flag": literature_flag} if literature_flag else {}),
        "notes": [
            "A report records what the reporter suspected or observed; it does not establish that a product caused "
            "the reaction. Only the latest version of a report is in the extract.",
            "serious_criteria lists the criteria the report marks as yes or no; criteria left blank are omitted.",
            *([LITERATURE_FLAG_NOTE] if literature_flag else []),
            *([twin_note] if twin_note else []),
        ],
        "source": source(db),
    }


@mcp.tool(annotations=READ_ONLY)
def database_status() -> dict[str, Any]:
    """Show which Health Canada extract the local database holds, whether a newer one exists, and any build progress.

    Calling it on a machine without the database starts the build (unless automatic builds are turned off) and
    reports its progress.

    Returns
    -------
    dict
        Readiness, the extract date, when it was downloaded and built, the result of the last check for a newer
        extract, row counts and load checks, and the build progress if a build is running.
    """
    manager = get_manager()
    try:
        db = manager.database()
    except ToolError as exc:
        return {"ready": False, "message": str(exc), "build": manager.status_dict(), "database": str(database_path())}
    meta = db.meta()
    return {
        "ready": True,
        "database": str(db.path),
        "extract": meta.get("extract_name"),
        "data_to": meta.get("extract_date"),
        "last_check_for_newer_extract": freshness(),
        "load_checks": meta.get("load_checks"),
        "build": manager.status_dict() if manager.status.stage != "not started" else None,
        "source": source_block(current_meta(db.path) or meta, freshness()),
    }
