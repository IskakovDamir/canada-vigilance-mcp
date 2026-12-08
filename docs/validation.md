# Validation against Health Canada's online search

The acceptance test for this server is that its counts match Health Canada's own Canada Vigilance Adverse Reaction Online Database search (https://cvp-pcv.hc-sc.gc.ca/arq-rei/?lang=eng) for the same filters.

Both sides used the extract with data to 2026-08-31 (`cvponline_extract_20260831.zip`, ZIP SHA-256 `ab86337068fb1f447d1aea144ce904a6c033ead63cb23523227d5cc63a3187b8`, Last-Modified 3 December 2026); the online search said it covered 1965-01-01 to 2026-08-31. The online searches were run on 2026-12-08 with all adverse reaction terms selected and the standard view. The server's values were computed first and written down before each online search, except the first two rows, which were the searches used to learn Health Canada's rules.

| Search | Health Canada | This server |
|---|---|---|
| Brand name GRAVOL, initial received date 1965-01-01 to 2026-08-31 | 615 | 615 |
| Brand name TRINTELLIX, same dates | 454 | 454 |
| Active ingredient dimenhydrinate (both list entries named dimenhydrinate), same dates | 1,099 | 1,099 |
| Active ingredient cyclobenzaprine, same dates | 685 | 685 |
| Active ingredient bisoprolol, same dates | 1,067 | 1,067 |
| Brand name GRAVOL, serious reports, initial received date 2000-01-01 to 2019-12-31 | 230 | 230 |
| Brand name TRINTELLIX, female, latest received date 2020-01-01 to 2024-12-31 | 82 | 82 |

## Rules learned from these searches

- A report counts for a product when the report names the product as suspect. TRINTELLIX has 454 reports with the product as suspect and one more report with it as interacting; Health Canada shows 454, so interacting is not counted. The server's default role is `suspect`, and `suspect_or_interacting` is available.
- A brand name selects every product record with that name: GRAVOL is five product records in the extract.
- An active ingredient selects the products whose ingredient list holds that name and the products whose brand name is that name. The extract's ingredient list for product 23260, named CYCLOBENZAPRINE, holds only cyclobenzaprine hydrochloride, yet Health Canada counts its reports under cyclobenzaprine: by ingredient list alone the count is 296, with the name rule it is 685, which is Health Canada's number. The same rule explains dimenhydrinate (1,096 by ingredient list, 1,099 with the name rule), and it predicted bisoprolol (1,067) before that search was run.
- Duplicate reports are counted separately, as Health Canada's caveat says. For GRAVOL, 184 of the 615 reports carry a duplicate link, and counting each group of linked duplicates once gives 464. The server reports all three numbers and keeps Health Canada's count as the main one.

## Rerunning the check

`tests/test_live.py` repeats the server side of these numbers against a database built from the 2026-08-31 extract (`uv run pytest --live`). When Health Canada publishes a newer extract, the counts change, so the live test skips itself unless the local database holds the 2026-08-31 extract.
