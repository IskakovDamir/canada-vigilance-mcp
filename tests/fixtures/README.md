# Canada Vigilance fixtures

These files are a small subset of the Canada Vigilance Adverse Reaction Online Database data extract dated 2026-08-31 (`cvponline_extract_20260831.zip`), downloaded on 2026-12-08 from Health Canada. They are the test fixtures for the offline tests of this package.

Source: Health Canada, Canada Vigilance Adverse Reaction Online Database, data extract, https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/canada-vigilance-online-database-data-extract.html

Licence: Open Government Licence - Canada, https://open.canada.ca/en/open-government-licence-canada. Contains information licensed under the Open Government Licence - Canada.

Health Canada's caveat applies to these data: the reports describe suspected associations, a report does not establish that a product caused a reaction, and the counts must not be read as incidence or risk or used to compare products.

## How the subset was cut

Every record is copied byte for byte from the extract, including the line breaks inside fields and the blank lines that follow them. The subset holds 102 reports and every row that refers to them in the report-level files:

- 4 reports received in each of 1965, 1966, 1967, 1968, 1969, 1999, 2000, 2025 and 2026 (random sample, seed 20261208), to test the two-digit-year century rule;
- all 41 reports that name GRAVOL (drug product 32661) as a suspect product, a product with reports spread over many years, to test counts and trends;
- up to 4 reports from each file whose records contain line breaks or double-quote characters inside fields, to test the parser. The first cut took the first four by report number, and none of them was one of the three records with a line break, so on 2026-12-08 the subset was extended from the same extract (SHA-256 ab86337068fb1f447d1aea144ce904a6c033ead63cb23523227d5cc63a3187b8) with report 907298215, whose drug 4426739 has a line break in `report_drug.txt` and `report_drug_indication.txt`, and with product 46289, whose name is split over two lines in `drug_products.txt`;
- report 000099507, which names PARNATE, LIBRIUM and PROSTIGMIN as suspect and has no reaction term, added on 2026-12-09 to test that such reports are left out of counts;
- four reports added on 2026-12-09 from the same extract to test the active-ingredient rule of Health Canada's search, which matches product names in capitals (see `docs/validation.md`): 001049760 and 000701188, which name CEFOTAXIME (product 28244, which lists cefotaxime) as suspect; 000099671, which names ISMELIN-ESIDRIX (product 25875, which lists guanethidine); and E2B_02059300, which names Trelegy Ellipta in mixed case (product 16772);
- report E2B_00701188, added on 2026-12-09 from the same extract to test how `get_report` reads a number given as digits alone: its digits are also the number of report 000701188, which is a different report;
- two reports added on 2026-12-09 from the same extract whose product names hold letters outside A to Z, to test that the ingredient rule capitalises them as Health Canada's search does: 000914232, which names "Stérilet Mirena" (product 59974, with no ingredient rows), and 000712323, which names an ARANESP product whose name holds the micro sign (product 14009, which lists darbepoetin alfa).

The first cut is in the order of the extract, and the records added later are appended at the end of each file.

`drug_products.txt` and `drug_product_ingredients.txt` hold the products named in those reports plus 6 products whose records are edge cases, product 46289 and three products added on 2026-12-09 that no report in the subset names: 42926, a second record named CEFOTAXIME that lists cefodizime, 35608, a record named TRELEGY ELLIPTA in capitals that lists umeclidinium bromide, and 8045, the record named STÉRILET MIRENA in capitals that lists levonorgestrel. The other records named TRELEGY ELLIPTA in capitals (16771, 18040 and 39112) are left out, so in the subset the ingredient name umeclidinium is listed only under the mixed-case product name. The five `*_lx.txt` lookup files are complete.

The subset already held, from the first cut, the reports 000212184 and 000212185, which have no initial received date, and report 000102220, which names GUANETHIDINE (product 24017, which lists guanethidine sulfate).

## Format facts found while cutting (2026-12-08)

- Fields are wrapped in double quotes and separated by `$`, with no header row.
- Some fields contain double-quote characters that are not escaped (for example a drug name with a quoted brand suffix), so a CSV reader that trusts quote characters merges records. Split on the three-character separator `"$"` and strip the outer quotes instead.
- Three records in the full extract contain a line break inside a field (one each in `report_drug.txt`, `report_drug_indication.txt` and `drug_products.txt`), and each is followed by a blank line. A record is complete when it has (number of columns - 1) separators and ends with a quote.
- Dates use `DD-MON-YY`. `DATRECEIVED` runs from 1965 to 2026, so the century must come from an explicit rule: any two-digit year greater than the extract's year (26) is 19xx.
