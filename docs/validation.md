# Validation against Health Canada's online search

The acceptance test for this server is that its counts match Health Canada's own Canada Vigilance Adverse Reaction Online Database search (https://cvp-pcv.hc-sc.gc.ca/arq-rei/?lang=eng) for the same filters.

Both sides used the extract with data to 2026-08-31 (`cvponline_extract_20260831.zip`, ZIP SHA-256 `ab86337068fb1f447d1aea144ce904a6c033ead63cb23523227d5cc63a3187b8`, Last-Modified 3 December 2026); the online search said it covered 1965-01-01 to 2026-08-31. The online searches were run on 2026-12-08 and 2026-12-09 with the standard view and, unless a row names a reaction term, with all adverse reaction terms selected. Unless a row says otherwise, the dates are the initial received dates 1965-01-01 to 2026-08-31.

The searches of 2026-12-08 and the first searches of 2026-12-09 were run while the server was written. The searches marked "audit" were run on 2026-12-09 by an audit of version 0.1.3 (an AI model, Claude, run as a separate reviewer), which found the counting errors that version 0.1.4 corrects. The column "This server" gives the count of version 0.1.4 on a database built from the same extract; where an earlier version gave another number, the row says so.

## Searches by brand name, with and without filters

| Search | Date of search | Health Canada | This server |
|---|---|---|---|
| Brand name GRAVOL | 2026-12-08 | 615 | 615 |
| Brand name TRINTELLIX | 2026-12-08 | 454 | 454 |
| Brand name GRAVOL, serious reports, initial received date 2000-01-01 to 2019-12-31 | 2026-12-08 | 230 | 230 |
| Brand name TRINTELLIX, female, latest received date 2020-01-01 to 2024-12-31 | 2026-12-08 | 82 | 82 |
| Brand name TNKASE | 2026-12-09 | 166 | 166 |
| Brand name TOBRADEX | 2026-12-09 | 24 | 24 |
| Brand name INVOKANA, list entry in capitals | 2026-12-09, audit | 1,119 | 1,119 |
| Brand name invokana, list entry in lower case | 2026-12-09, audit | 1,119 | 1,119 |
| Brand name TRELEGY ELLIPTA, list entry in capitals | 2026-12-09, audit | 543 | 543 |
| Brand name Trelegy Ellipta, list entry in mixed case | 2026-12-09, audit | 543 | 543 |
| Brand name APO-HYDRO | 2026-12-09, audit | 62 | 62 |
| Brand name RADIOTHERAPY | 2026-12-09, audit | 51 | 51 |
| Brand name DIPROSONE CREAM 0.05% | 2026-12-09, audit | 1 | 1 |
| Brand name ZYLOPRIM | 2026-12-09, audit | 180 | 180 (181 up to 0.1.3) |
| Brand name ZYLOPRIM, latest received date 1965-01-01 to 2026-08-31 | 2026-12-09, audit | 181 | 181 |
| Brand name METOPROLOL | 2026-12-09, audit | 1,831 | 1,831 (1,833 up to 0.1.3) |
| Brand name GRAVOL, age 18 to 65 | 2026-12-09, audit | 406 | 406 |
| Brand name GRAVOL, age 0 to 1 | 2026-12-09, audit | 15 | 15 |
| Brand name GRAVOL, age 66 to 150 | 2026-12-09, audit | 69 | 69 |
| Brand name GRAVOL, age 65 to 65 | 2026-12-09, audit | 28 | 28 |
| Brand name GRAVOL, reaction term Nausea (preferred term) | 2026-12-09, audit | 183 | 183 |
| Brand name GRAVOL, reaction term Gastrointestinal disorders (system organ class) | 2026-12-09, audit | 291 | 291 (refused up to 0.1.3) |

## Searches by active ingredient

The column "0.1.3" gives what versions 0.1.2 and 0.1.3 returned for the same search.

| Active ingredient | Date of search | Health Canada | 0.1.3 | 0.1.4 |
|---|---|---|---|---|
| dimenhydrinate (both list entries named dimenhydrinate) | 2026-12-08 | 1,099 | 1,099 | 1,099 |
| cyclobenzaprine | 2026-12-08 | 685 | 685 | 685 |
| bisoprolol | 2026-12-08 | 1,067 | 1,067 | 1,067 |
| tranylcypromine | 2026-12-09 | 197 | 197 | 197 |
| neostigmine methylsulfate | 2026-12-09 | 46 | 46 | 46 |
| trastuzumab (two list entries) | 2026-12-09 | 2,909 | 2,908 | 2,909 |
| aesculus hippocastanum extract | 2026-12-09 | 30 | 29 | 30 |
| camellia sinensis dry leaf | 2026-12-09 | 267 | 234 | 267 |
| warfarin | 2026-12-09, audit | 3,258 | 2,063 | 3,258 |
| oxycodone | 2026-12-09, audit | 6,893 | 4,613 | 6,893 |
| sertraline | 2026-12-09, audit | 3,081 | 2,315 | 3,081 |
| acetylsalicylic acid | 2026-12-09, audit | 10,497 | 8,398 | 10,497 |
| vitamin d | 2026-12-09, audit, and again while 0.1.4 was written | 4,843 | 1,275 | 4,843 |
| ranitidine | 2026-12-09, audit | 2,224 | 1,335 | 2,224 |
| cefodizime | 2026-12-09, audit, and again while 0.1.4 was written | 77 | 0 | 77 |
| indometacin | 2026-12-09, audit | 1,658 | 1,925 | 1,658 |
| guanethidine | 2026-12-09, audit | 1 | 25 | 1 |
| magnesium hydroxide | 2026-12-09, audit | 421 | 402 | 421 |
| pregabalin | 2026-12-09, audit | 5,254 | 5,250 | 5,254 |
| umeclidinium bromide | 2026-12-09, audit, and again while 0.1.4 was written | 2,894 | 2,760 | 2,894 |
| wasp venom protein | 2026-12-09 | 1 | 2 | 1 |
| levonorgestrel | 2026-12-09 | 10,170 | 10,167 | 10,170 |
| darbepoetin alfa | 2026-12-09 | 815 | 817 | 815 |
| pregabalin, initial received date 2016-04-27 to 2016-04-27 | 2026-12-09, audit | 1 | 2 | 1 |
| oxycodone, reaction term Serotonin syndrome | 2026-12-09, audit | 28 | 28 | 28 |

The first 23 rows were used to find the rule that 0.1.4 implements, so they show that the rule fits them. The next table is a test of the finished rule: four ingredients were chosen for the large change of their count between 0.1.3 and 0.1.4, the count of 0.1.4 was written down (2026-12-09, 18:39 UTC), and only then was each one searched on Health Canada's site (18:39 to 18:41 UTC).

| Active ingredient | Date of search | 0.1.3 | 0.1.4, written down before the search | Health Canada |
|---|---|---|---|---|
| atorvastatin | 2026-12-09 | 4,668 | 5,717 | 5,717 |
| duloxetine | 2026-12-09 | 2,189 | 3,074 | 3,074 |
| amlodipine | 2026-12-09 | 3,024 | 3,599 | 3,599 |
| acetaminophen | 2026-12-09 | 14,100 | 15,144 | 15,144 |

## Rules learned from these searches

- A report counts for a product when the report names the product as suspect. TRINTELLIX has 454 reports with the product as suspect and one more report with it as interacting; Health Canada shows 454, so interacting is not counted. The server's default role is `suspect`, and `suspect_or_interacting` is available.
- A brand name selects every product record with that name, whatever its case: GRAVOL is five product records in the extract, and the search's list entries INVOKANA and invokana give the same 1,119 reports.
- An active ingredient selects reports through the names of the products that list it. The section "The active-ingredient rule" below gives the rule and how it was found.
- A report counts only when it has at least one reaction term. Found on 2026-12-09 while checking the agent evaluation's answers: Health Canada's search shows 197 tranylcypromine reports and the extract holds 198 that name it as suspect. Collecting the report numbers from the search's result pages showed that the one left out, 000099507 (1968), has no reaction term in the extract. In the whole extract 587 reports have no reaction term, and 578 of them name a suspect product. Versions 0.1.0 and 0.1.1 counted them; from 0.1.2 the counts leave them out, and `get_report` still returns them.
- A report counts by initial received date only when it has one. Three reports in the extract have a latest received date and no initial received date: 000165610, which names ZYLOPRIM, and 000212184 and 000212185, which name METOPROLOL. Health Canada's search shows 180 ZYLOPRIM reports by initial received date and 181 by latest received date over the same dates. Versions up to 0.1.3 counted the three reports whenever no date filter was given; from 0.1.4 the initial-date basis leaves them out, `date_basis="latest"` counts them, and a note in the answer gives the number left out.
- An age range with both ends keeps the reports whose age in years lies in the range, ends included. The four GRAVOL rows above match.
- A reaction term can be a MedDRA preferred term or a system organ class, and a report passes when it lists the term or, for a system organ class, any preferred term of that class.
- Duplicate reports are counted separately, as Health Canada's caveat says. For GRAVOL, 184 of the 615 reports carry a duplicate link, and counting each group of linked duplicates once gives 464. The server reports all three numbers and keeps Health Canada's count as the main one. The search does not show the two duplicate numbers; they come from the extract's report links.

## The active-ingredient rule

A report counts for an active ingredient when it has a suspect product row whose product name, written in capitals, equals the product name of a row of the ingredient list (`drug_product_ingredients.txt`) that carries the ingredient. In the columns of the extract: `UPPER(report_drug.DRUGNAME)` equals `drug_product_ingredients.DRUGNAME` for a row whose `ACTIVE_INGREDIENT_NAME` is the chosen name. The reaction term rule and the date rule above apply as for a brand name.

Three properties of this rule explain the numbers in the table.

- The match is on the text of the product name, and the product id plays no part. Several product records can have the same name and different ingredient lists, and every report that names any of them counts. One record named CEFOTAXIME (product 42926) lists cefodizime. The single report that names that record gives it as a concomitant product, and the 77 reports that Health Canada shows for cefodizime all name the other record called CEFOTAXIME (product 28244), which lists only cefotaxime. In the same way the 4,843 reports for vitamin d include 952 that name ACTONEL and 928 that name SYNTHROID, because product records with these names list vitamin d among their ingredients. The server therefore returns, with every ingredient count, the product names behind it and the number of counted reports that name each (`selection.product_names`).
- A product whose brand name is the ingredient name counts only when a row of the ingredient list says so. The product named GUANETHIDINE lists guanethidine sulfate, and Health Canada shows 1 report for guanethidine, the one report that names ISMELIN-ESIDRIX.
- Only the product name of the report is put in capitals. A product name that the ingredient list itself writes with lower-case letters matches nothing: the list holds both "TRELEGY ELLIPTA" and "Trelegy Ellipta", reports written either way count through the first, and an ingredient listed only under the second gets no reports from this product. Capitals cover letters outside A to Z: é becomes É, and the micro sign µ becomes the Greek capital Μ. The last three rows of the first group in the table decide this. With capitals for a to z alone the counts would be 2 for wasp venom protein, 10,169 for levonorgestrel and 817 for darbepoetin alfa.

How the rule was found: versions up to 0.1.3 selected the product records that list the ingredient, added the product records whose brand name is the ingredient name, and matched reports on the product id. That rule was built on 2026-12-08 from two searches (dimenhydrinate and cyclobenzaprine) and predicted a third (bisoprolol), and it failed for three of four ingredients drawn at random on 2026-12-09 (trastuzumab, aesculus hippocastanum extract, camellia sinensis dry leaf). Version 0.1.2 and 0.1.3 explained this by saying that Health Canada's search "groups ingredients with information that the extract does not contain". That explanation was wrong: the extract contains everything the search uses. On 2026-12-09 the audit searched twelve more ingredients and tested nine candidate rules against the 20 counts then known. One rule reproduced all 20, the one stated above with capitals for the letters a to z. The three searches with letters outside A to Z were then run while 0.1.4 was written and extended the rule to those letters.

How much changed: the extract with data to 2026-08-31 holds 20,509 active ingredient names, and 18,308 of them have at least one report under the old or the new rule. For 7,031 of these names (38%) the count of 0.1.4 differs from the count of 0.1.3. The count of 0.1.3 was lower for 6,839 names and higher for 192, and it was off by more than a tenth of the larger count for 4,330 names. Among the 1,826 names with 1,000 reports or more, 1,547 changed. Counts by brand name were not affected by this rule.

## Known differences

- An age range with no upper limit. With "From 66, To All" Health Canada's search shows 149 reports for GRAVOL (2026-12-09, audit): the 69 reports with an age of 66 or more and the 80 reports with no age at all. `age_from=66` gives 69 and a note that 80 reports without an age were left out. A range with both ends, such as 66 to 150, gives 69 on both sides. A range with no lower limit was not searched.
- Brand names that differ only in the case of a letter outside A to Z, for example "STÉRILET MIRENA" and "Stérilet Mirena", are two brand names for the server. Whether Health Canada's search joins them was not checked. The extract holds 342 product names with characters outside plain ASCII.

## Rerunning the check

`tests/test_live.py` repeats the server side of every number on this page against a database built from the 2026-08-31 extract (`uv run pytest --live -m live`). When Health Canada publishes a newer extract, the counts change, so these tests skip themselves unless the local database holds the 2026-08-31 extract. The same file holds checks that run on any extract (the build, the load checks, the tables and a few well-known names), and a weekly workflow runs them on the extract Health Canada serves that week.
