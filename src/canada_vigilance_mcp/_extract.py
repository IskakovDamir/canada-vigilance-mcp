"""Read Health Canada's Canada Vigilance data extract.

The download is a ZIP that holds a second ZIP, ``cvponline_extract_YYYYMMDD.zip``, whose name gives the data cut-off
date. The inner ZIP holds 13 text files with no header row. Every field is wrapped in double quotes and fields are
separated by ``$``. Some fields contain double quotes that are not escaped and a few contain line breaks, so a CSV
reader that trusts quote characters merges records. This module splits on the three characters ``"$"`` instead and
treats a record as complete when it holds ``columns - 1`` separators and ends with a quote.

Dates are written ``DD-MON-YY``. The received dates run from 1965 to the extract date, so the century cannot come from
Python's ``%y`` (which reads 65 as 2065). :func:`parse_date` uses an explicit rule: a two-digit year greater than the
last two digits of the extract year belongs to the 1900s, any other to the 2000s.
"""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path

SEPARATOR = '"$"'

# Column names as printed on Health Canada's data structure page (dated 2025-05-29), in file order.
COLUMNS: dict[str, tuple[str, ...]] = {
    "reports": (
        "REPORT_ID",
        "REPORT_NO",
        "VERSION_NO",
        "DATRECEIVED",
        "DATINTRECEIVED",
        "MAH_NO",
        "REPORT_TYPE_CODE",
        "REPORT_TYPE_ENG",
        "REPORT_TYPE_FR",
        "GENDER_CODE",
        "GENDER_ENG",
        "GENDER_FR",
        "AGE",
        "AGE_Y",
        "AGE_UNIT_ENG",
        "AGE_UNIT_FR",
        "OUTCOME_CODE",
        "OUTCOME_ENG",
        "OUTCOME_FR",
        "WEIGHT",
        "WEIGHT_UNIT_ENG",
        "WEIGHT_UNIT_FR",
        "HEIGHT",
        "HEIGHT_UNIT_ENG",
        "HEIGHT_UNIT_FR",
        "SERIOUSNESS_CODE",
        "SERIOUSNESS_ENG",
        "SERIOUSNESS_FR",
        "DEATH",
        "DISABILITY",
        "CONGENITAL_ANOMALY",
        "LIFE_THREATENING",
        "HOSP_REQUIRED",
        "OTHER_MEDICALLY_IMP_COND",
        "REPORTER_TYPE_ENG",
        "REPORTER_TYPE_FR",
        "SOURCE_CODE",
        "SOURCE_ENG",
        "SOURCE_FR",
        "E2B_IMP_SAFETYREPORT_ID",
        "AUTHORITY_NUMB",
        "COMPANY_NUMB",
    ),
    "drug_products": ("DRUG_PRODUCT_ID", "DRUGNAME"),
    "drug_product_ingredients": (
        "DRUG_PRODUCT_INGREDIENT_ID",
        "DRUG_PRODUCT_ID",
        "DRUGNAME",
        "ACTIVE_INGREDIENT_ID",
        "ACTIVE_INGREDIENT_NAME",
    ),
    "reactions": (
        "REACTION_ID",
        "REPORT_ID",
        "DURATION",
        "DURATION_UNIT_ENG",
        "DURATION_UNIT_FR",
        "PT_NAME_ENG",
        "PT_NAME_FR",
        "SOC_NAME_ENG",
        "SOC_NAME_FR",
        "MEDDRA_VERSION",
    ),
    "outcome_lx": ("OUTCOME_LX_ID", "OUTCOME_CODE", "OUTCOME_EN", "OUTCOME_FR"),
    "gender_lx": ("GENDER_LX_ID", "GENDER_CODE", "GENDER_EN", "GENDER_FR"),
    "report_type_lx": ("REPORT_TYPE_LX_ID", "REPORT_TYPE_CODE", "REPORT_TYPE_EN", "REPORT_TYPE_FR"),
    "seriousness_lx": ("SERIOUSNESS_LX_ID", "SERIOUSNESS_CODE", "SERIOUSNESS_EN", "SERIOUSNESS_FR"),
    "source_lx": ("SOURCE_LX_ID", "SOURCE_CODE", "SOURCE_EN", "SOURCE_FR"),
    "report_links": ("REPORT_LINK_ID", "REPORT_ID", "RECORD_TYPE_ENG", "RECORD_TYPE_FR", "REPORT_LINK_NO"),
    "report_drug": (
        "REPORT_DRUG_ID",
        "REPORT_ID",
        "DRUG_PRODUCT_ID",
        "DRUGNAME",
        "DRUGINVOLV_ENG",
        "DRUGINVOLV_FR",
        "ROUTEADMIN_ENG",
        "ROUTEADMIN_FR",
        "UNIT_DOSE_QTY",
        "DOSE_UNIT_ENG",
        "DOSE_UNIT_FR",
        "FREQUENCY",
        "FREQ_TIME",
        "FREQUENCY_TIME_ENG",
        "FREQUENCY_TIME_FR",
        "FREQ_TIME_UNIT_ENG",
        "FREQ_TIME_UNIT_FR",
        "THERAPY_DURATION",
        "THERAPY_DURATION_UNIT_ENG",
        "THERAPY_DURATION_UNIT_FR",
        "DOSAGEFORM_ENG",
        "DOSAGEFORM_FR",
    ),
    "report_drug_indication": (
        "REPORT_DRUG_ID",
        "REPORT_ID",
        "DRUG_PRODUCT_ID",
        "DRUGNAME",
        "INDICATION_NAME_ENG",
        "INDICATION_NAME_FR",
    ),
    "literature_reference": ("REPORT_ID", "REPORT_NO", "VERSION_NO", "SEQ_LITERATURE", "LITERATURE_REFERENCE"),
}

MONTHS = {
    m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1)
}
_DATE = re.compile(r"(\d{2})-([A-Z]{3})-(\d{2})")
_INNER_NAME = re.compile(r"cvponline_extract_(\d{8})(?:\.zip)?$")


class ExtractFormatError(ValueError):
    """The extract does not have the layout this reader expects."""


def parse_date(text: str, extract_year: int) -> str | None:
    """Convert ``DD-MON-YY`` to an ISO date, placing years above the extract year's last two digits in the 1900s.

    With an extract from 2026, ``01-JAN-65`` becomes 1965-01-01 and ``31-AUG-26`` becomes 2026-08-31. An empty
    field gives ``None``.
    """
    if not text:
        return None
    match = _DATE.fullmatch(text.strip())
    if not match or match.group(2) not in MONTHS:
        raise ExtractFormatError(f"Unexpected date {text!r}; expected DD-MON-YY.")
    day, month, yy = int(match.group(1)), MONTHS[match.group(2)], int(match.group(3))
    century = 1900 if yy > extract_year % 100 else 2000
    try:
        return date(century + yy, month, day).isoformat()
    except ValueError as exc:
        raise ExtractFormatError(f"Invalid date {text!r}: {exc}.") from exc


def to_int(text: str) -> int | None:
    """Parse an integer field, returning ``None`` for an empty field."""
    return int(text) if text else None


def to_float(text: str) -> float | None:
    """Parse a decimal field, returning ``None`` for an empty field."""
    return float(text) if text else None


def records(lines: Iterable[str], columns: int, *, name: str = "file") -> Iterator[list[str]]:
    r"""Yield the fields of each record in ``lines``.

    A record may span several lines when a field contains a line break; the parts are joined with ``\n``. Blank
    lines between records are skipped. A record with more separators than ``columns - 1``, or a file that ends
    inside a record, raises :class:`ExtractFormatError`.
    """
    wanted = columns - 1
    buffer: str | None = None
    start = 0
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        if buffer is None:
            if not line:
                continue
            buffer, start = line, number
        else:
            buffer = f"{buffer}\n{line}"
        separators = buffer.count(SEPARATOR)
        if separators == wanted and len(buffer) >= 2 and buffer[0] == '"' and buffer[-1] == '"':
            yield buffer[1:-1].split(SEPARATOR)
            buffer = None
        elif separators > wanted:
            raise ExtractFormatError(
                f"{name}: the record starting on line {start} has {separators + 1} fields, expected {columns}."
            )
    if buffer is not None:
        raise ExtractFormatError(f"{name}: the file ends inside the record starting on line {start}.")


def extract_date_from_name(name: str) -> date:
    """Read the data cut-off date from a name such as ``cvponline_extract_20260831.zip``."""
    match = _INNER_NAME.search(Path(name).name)
    if not match:
        raise ExtractFormatError(f"{name!r} does not look like cvponline_extract_YYYYMMDD.")
    digits = match.group(1)
    return date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))


class Extract:
    """Access to the 13 files of one extract, from the downloaded ZIP, the inner ZIP or an unpacked folder."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._stack = contextlib.ExitStack()
        self._zip: zipfile.ZipFile | None = None
        self._folder: Path | None = None
        if self.path.is_dir():
            self._folder = self.path
            self.inner_name = self.path.name
        else:
            self._open_zip()
        self.extract_date = extract_date_from_name(self.inner_name)

    def _open_zip(self) -> None:
        outer = self._stack.enter_context(zipfile.ZipFile(self.path))
        names = outer.namelist()
        if any(n.lower().endswith(".txt") for n in names):
            self._zip, self.inner_name = outer, self.path.name
            return
        inner = [n for n in names if _INNER_NAME.search(n)]
        if len(inner) != 1:
            raise ExtractFormatError(f"{self.path.name} holds {names}, expected one cvponline_extract_YYYYMMDD.zip.")
        self.inner_name = Path(inner[0]).name
        info = outer.getinfo(inner[0])
        if info.compress_type == zipfile.ZIP_STORED:
            handle = self._stack.enter_context(outer.open(info))
        else:
            spool = self._stack.enter_context(tempfile.TemporaryFile(dir=self.path.parent))
            with outer.open(info) as source:
                shutil.copyfileobj(source, spool, 1024 * 1024)
            spool.seek(0)
            handle = spool
        self._zip = self._stack.enter_context(zipfile.ZipFile(handle))

    def _member(self, table: str) -> str:
        assert self._zip is not None
        for name in self._zip.namelist():
            if Path(name).name.lower() == f"{table}.txt":
                return name
        raise ExtractFormatError(f"The extract has no {table}.txt; it holds {self._zip.namelist()}.")

    def rows(self, table: str) -> Iterator[list[str]]:
        """Yield the records of one table, for example ``rows("reports")``."""
        columns = len(COLUMNS[table])
        if self._folder is not None:
            with open(self._folder / f"{table}.txt", encoding="utf-8", newline="") as handle:
                yield from records(handle, columns, name=f"{table}.txt")
            return
        assert self._zip is not None
        with self._zip.open(self._member(table)) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            try:
                yield from records(text, columns, name=f"{table}.txt")
            except UnicodeDecodeError as exc:
                raise ExtractFormatError(f"{table}.txt is not valid UTF-8: {exc}.") from exc

    def close(self) -> None:
        """Close the archives and remove any temporary copy of the inner ZIP."""
        self._stack.close()

    def __enter__(self) -> Extract:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
