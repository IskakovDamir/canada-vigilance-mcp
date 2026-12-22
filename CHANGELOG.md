# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## 0.1.7 (2026-12-22)

This version changes no code: every tool answers as in 0.1.6. The README was shortened, and the page of the package on PyPI shows the new README.

## 0.1.6 (2026-12-22)

This version changes no code: every tool answers as in 0.1.5, and a database built by an earlier version is used as it is. The README and the records of the reviews in this changelog and in `docs/` were reworded, and the page of the package on PyPI shows the new README.

## 0.1.5 (2026-12-22)

This version changes no code and no count: every tool answers as in 0.1.4, and a database built by 0.1.4 is used as it is. It brings the documentation written since 0.1.4 to PyPI, where the project page shows the README of the release.

- The README suggests a first question to try once the server is connected, says that the project is independent of Health Canada, and says how AI was used to build and review it and how fast issues are read.
- `docs/validation.md` says that the audit of 0.1.3 was made by an AI model, and the entry for 0.1.4 below names it.
- `CITATION.cff` is new, so GitHub shows a citation for the repository.
- `docs/release_check_0.1.4.md` records the checks of the 0.1.4 release.

## 0.1.4

This version corrects counts. It follows an audit of 0.1.3 on 2026-12-09 by an AI model run as a separate reviewer, and every count from Health Canada's search below is recorded in `docs/validation.md` with the date of the search. The local database is rebuilt once after the update.

Counts that were wrong in earlier versions:

- Counts for an active ingredient (`summarize_reports`, `top_reactions` and `search_products` with ingredients, in 0.1.0 to 0.1.3). These versions selected the product records that list the ingredient, added the products whose brand name is the ingredient name, and matched reports on the product id. Health Canada's search matches on the product name: a report counts when the name of a suspect product on it, in capitals, is the name of a product record that lists the ingredient. Version 0.1.4 uses that rule. In the extract with data to 2026-08-31 the old rule gave a different count for 7,031 of the 18,308 ingredient names with reports (38%), lower for 6,839 names and higher for 192. Health Canada's count, which 0.1.4 now returns, and the count of 0.1.3 in brackets: warfarin 3,258 (2,063), oxycodone 6,893 (4,613), sertraline 3,081 (2,315), acetylsalicylic acid 10,497 (8,398), vitamin d 4,843 (1,275), ranitidine 2,224 (1,335), cefodizime 77 (0), umeclidinium bromide 2,894 (2,760), magnesium hydroxide 421 (402), camellia sinensis dry leaf 267 (234), pregabalin 5,254 (5,250), trastuzumab 2,909 (2,908), aesculus hippocastanum extract 30 (29), indometacin 1,658 (1,925), guanethidine 1 (25). Four more ingredients were searched on Health Canada's site after the count of 0.1.4 had been written down, and all four matched: atorvastatin 5,717 (4,668), duloxetine 3,074 (2,189), amlodipine 3,599 (3,024) and acetaminophen 15,144 (14,100). Product names are put in capitals with letters outside A to Z included, as the search does (darbepoetin alfa 815, levonorgestrel 10,170). Counts by brand name did not use this rule.
- Earlier versions of the README and of `docs/validation.md` said that Health Canada's search groups ingredients with information that the extract does not contain. That statement was wrong, and it has been removed: the extract contains everything the search uses.
- `products_for_reaction` with `group_by="ingredient"` (0.1.0 to 0.1.3) used a third rule and listed every synonym as a row of its own. For Serotonin syndrome it gave 16 reports for oxycodone, where Health Canada's search and `summarize_reports` give 28. It now uses the same rule as the other tools, and ingredient names that select the same product names share one row, with the other names in `names_with_same_products`.
- Counts by initial received date, the default (0.1.0 to 0.1.3). Three reports of the 2026-08-31 extract have no initial received date (000165610, 000212184 and 000212185), and they were counted whenever no date filter was given: ZYLOPRIM gave 181 where Health Canada's search shows 180, and METOPROLOL 1,833 where it shows 1,831. Any other count that includes one of these three reports was too high in the same way. They are now left out on the initial-date basis, and a note gives the number left out.

Other corrections:

- A date that is not a calendar date is refused. `date_to="2019-13"` ended with a bare "Error executing tool", and `date_from="2019-13"`, 2019-02-31 and 2019-06-31 were accepted and compared as text.
- An argument that a tool does not have, such as `year=2019`, is refused. It was dropped before, and the count for all years came back.
- Blank reaction terms (`reaction_terms=[" "]`) are refused; they gave 0 reports.
- `get_report` reads an E2B report number in any case and with or without its separator (`e2b_02316714`, `E2B-02316714`) and from the digits alone, and its error states both forms of a report number. Digits alone are read as the nine-digit number first; when an E2B report has the same digits, a note names it.
- `get_report` no longer returns the letter N or Y as a literature reference. The 218,600 reports whose row holds N got `literature_references: ["N"]`. The list now holds citations only, and the letter is returned as `literature_reference_flag` with a note that Health Canada's description of the extract does not explain it.
- The build lock is now an operating-system lock that the building process holds on the lock file for the whole build. The system releases it when that process ends, so a build that was killed no longer blocks the next one; the lock file of earlier versions blocked every build for 15 minutes. Two processes cannot build at the same time, and when another process is building, the answer says so and names the process. Two tool calls that arrive together start one build.
- Every message that asks for a build names `uvx canada-vigilance-mcp build` as well as `canada-vigilance-mcp build`, since people who start the server with `uvx` have no such command.
- The citation of a database built with `build --from-file` gives the day of the build and says that the database came from a local file. It said "Accessed" with the date of the day and so changed every day.
- `top_reactions` orders terms with the same count by term. `canada-vigilance-mcp -h` shows the help (`--host` keeps its long form). The first progress line of `build` no longer says "not started".

New:

- `search_reaction_terms` finds MedDRA preferred terms and system organ classes with their report counts, and it understands American spelling ("diarrhea" finds Diarrhoea). An unknown reaction term now gets close matches and the name of this tool in the error; "Diarrhea", "Anemia" and "Hemorrhage" used to fail with no suggestion.
- A system organ class is accepted wherever a reaction term is, as in Health Canada's search (291 GRAVOL reports for Gastrointestinal disorders on both sides).
- An exact brand name lists the longer brand names that contain it, with their counts, under `selection.brand_names_containing`. OZEMPIC has 310 reports, and eight longer names bring the total to 1,250.
- An ingredient count lists the product names behind it, with the number of counted reports that name each, under `selection.product_names`.
- An age filter says how many reports without an age it leaves out. Health Canada's search adds these reports when its upper age limit is left at "All" (149 for GRAVOL from 66, against 69 with `age_from=66`); a range with both ends gives the same count on both sides. The README and `docs/validation.md` describe the difference.
- Every tool is marked read-only, the arguments `search_by`, `match`, `level` and `group_by` are enumerations in the tool schemas, and the server reports its version when a client connects.
- A weekly workflow builds the database from the extract Health Canada serves that week and runs the live tests, which now include checks that hold for any extract.

Changed in the answers:

- For a selection by ingredient, `selection` holds `product_names` and `product_names_matched` where it held `products` and `products_matched`. `search_products` with `search_by="ingredient"` returns `product_names` where it returned `products`.
- The database has schema version 2 and is about 1.65 GB (1.3 GB before). A database built by an earlier version is rebuilt on first use, or with `uvx canada-vigilance-mcp build`.
- The package metadata gives the licence as the SPDX expression `MIT` with the licence file.

## 0.1.3

- The README, which PyPI shows as the package description, has an Evaluation section with this server's results in the agent evaluation [health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) and a link to its results. No change to the code.

## 0.1.2

- Counts leave out reports that have no reaction term, as Health Canada's online search does. In the extract with data to 2026-08-31, 578 reports with a suspect product have no reaction term; 0.1.0 and 0.1.1 counted them, so a count could be higher by the number of such reports for that product (tranylcypromine: 198 before, 197 now, the same as Health Canada's search). `get_report` still returns these reports.
- `docs/validation.md` lists the new checks, including active ingredients for which Health Canada's search groups ingredients differently from the extract's ingredient lists.

## 0.1.1

- The package description on PyPI now gives the PyPI install commands; version 0.1.0 still showed the earlier text saying that the package was not on PyPI yet. No change to the code.

## 0.1.0 (first release)

- Builds a local SQLite database from Health Canada's Canada Vigilance Adverse Reaction Online Database extract on the user's machine, in the background on first use, with a `build` and a `status` command.
- Tools: `search_products`, `summarize_reports`, `top_reactions`, `products_for_reaction`, `get_report` and `database_status`.
- Counts follow Health Canada's own search rules (suspect products only, brand and ingredient matching, initial received date, age groups), and match Health Canada's online search in all seven validation cases in `docs/validation.md`; duplicates are counted as Health Canada counts them, with the collapsed count beside them.
- Every answer carries Health Canada's caveat that report counts cannot be used to estimate incidence or risk.
