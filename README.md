# canada-vigilance-mcp

<!-- mcp-name: io.github.IskakovDamir/canada-vigilance-mcp -->

This is an independent open-source project. It has no affiliation with Health Canada, and Health Canada does not endorse it.

An MCP server that gives AI agents product-level report counts and trends from Health Canada's Canada Vigilance Adverse Reaction Online Database: how many reports name a drug or active ingredient, how they spread over years, seriousness, outcome, sex, age and report source, which reaction terms they list, and the full content of single reports.

The server downloads Health Canada's monthly data extract once, loads it into a local SQLite database and answers from there, so every count is reproducible against a named extract. Its counts follow the rules of Health Canada's own online search, and they equal the number that search shows in all 51 checks recorded in [docs/validation.md](docs/validation.md): searches by brand name and by active ingredient, with dates, seriousness, sex, age ranges and reaction terms. Versions up to 0.1.3 counted the reports for an active ingredient by a rule that differs from Health Canada's and gave a different count for 38% of the 18,308 ingredient names that have reports; [CHANGELOG.md](CHANGELOG.md) says which counts were affected. Every response carries a `source` block with the extract date, the citation, the licence and Health Canada's caveat.

Status: the package is on [PyPI](https://pypi.org/project/canada-vigilance-mcp/) (first release 2026-12-08). The project is young; please report problems as GitHub issues. Issues are read within a week.

## What the counts mean

Canada Vigilance holds spontaneous reports of suspected adverse reactions sent to Health Canada by health professionals, consumers and manufacturers. Each report is the suspicion or observation of the person who made it. Adverse reactions are under-reported, and neither the number of reactions that occurred nor the number of people who took a product is known. Health Canada therefore says that report counts must not be used to determine the incidence of a reaction or to estimate the risk of a product, and that numerical comparisons should not be made between reactions associated with different products. This server reports counts of reports only. It computes no rates, no percentages and no disproportionality statistics, and it repeats the caveat in every response.

## Install

The first run downloads about 365 MB from Health Canada and builds a database of about 1.65 GB in your user cache folder, which takes a few minutes (five minutes on an Apple M4 laptop with the cache folder on an external USB disk). You can do this ahead of time:

```bash
uvx canada-vigilance-mcp build
```

If you skip this step, the first tool call starts the build in the background and asks the agent to try again in a few minutes. Set `CANADA_VIGILANCE_MCP_AUTO_BUILD=0` to turn that off, in which case the tools explain how to run the build command instead. A database built by version 0.1.3 or earlier is rebuilt once in the same way, because 0.1.4 needs columns and indexes that the older database does not have.

With pip, in a virtual environment with Python 3.11 or newer:

```bash
pip install canada-vigilance-mcp
canada-vigilance-mcp build
canada-vigilance-mcp
```

`canada-vigilance-mcp` alone runs the server over stdio. `canada-vigilance-mcp --transport streamable-http --port 8000` serves it over HTTP on 127.0.0.1. `canada-vigilance-mcp status` prints the extract date and the load checks of the local database, and `canada-vigilance-mcp build --from-file extract_extrait.zip` builds from a ZIP you downloaded yourself. Without `pip install`, put `uvx` in front of each command, for example `uvx canada-vigilance-mcp status`.

## Connect it to a client

Claude Desktop: add this to `claude_desktop_config.json` (Settings, Developer, Edit Config) and restart the app.

```json
{
  "mcpServers": {
    "canada-vigilance": {
      "command": "uvx",
      "args": ["canada-vigilance-mcp"]
    }
  }
}
```

Claude Code:

```bash
claude mcp add canada-vigilance -- uvx canada-vigilance-mcp
```

Cursor: put the same `mcpServers` block as for Claude Desktop into `.cursor/mcp.json` in your project, or into `~/.cursor/mcp.json` for all projects.

## A first question

Once the server is connected, you can try it with a question such as this one:

> How many Canada Vigilance reports are there for the active ingredient warfarin, and how many of them are serious?

An agent can answer it with two tools: `search_products(query="warfarin", search_by="ingredient", match="begins_with")` lists the ingredient names that begin with warfarin, with the number of reports for each, and `summarize_reports(ingredients=["warfarin"])` counts the reports for the name warfarin. The values below come from calling these two tools directly through an MCP client, with no model involved, on 2026-12-21 with version 0.1.4 and the extract with data to 2026-08-31, which the answer names in `source.data_to`.

- `summarize_reports` counts 3,258 reports for warfarin, through the product names WARFARIN (2,059 reports), COUMADIN (1,198), ATHROMBIN-K (2) and WARX (2). Health Canada's online search showed the same 3,258 for the active ingredient warfarin on 2026-12-09 (see [docs/validation.md](docs/validation.md)).
- Of the 3,258 reports, 2,766 are marked serious and 492 not serious. 592 carry a duplicate flag, and 2,897 remain when each group of linked duplicates counts once.
- `search_products` lists eight ingredient names that begin with warfarin. The first four are sodium-salt names, warfarin sodium among them: they appear in the product records of 33 product names and select 4,184 reports each, 3,542 of them serious, because those product names also include TARO-WARFARIN (366 reports), WARFARIN SODIUM (259) and APO-WARFARIN (240). The names warfarin, warfarin natrium and warfarinum natricum select 3,258 reports each, and warfarin potassium selects 1. The comparison with Health Canada's online search covers the name warfarin only, so an answer should say which ingredient name it counted, and `selection.product_names` in each answer shows the product names behind a count.

Health Canada updates the extract monthly, so the same call on a newer extract can give other counts. Every answer repeats Health Canada's caveat: these are counts of reports of suspected reactions, which must not be used to determine the incidence of a reaction or the risk of warfarin, or to compare it with other products. If you skipped the build step under Install, the first call starts the download of about 365 MB and the build, and asks the agent to call again in a few minutes.

## Tools

The example results below come from the extract with data to 2026-08-31, queried on 2026-12-09 with version 0.1.4.

| Tool | What it returns | Example call |
|---|---|---|
| `search_products` | Brand names or active ingredients matching a few letters, with the number of reports that name each as suspect | `search_products(query="gravol", match="begins_with")` lists GRAVOL (5 product records, 615 reports) first |
| `search_reaction_terms` | Reaction terms (MedDRA preferred terms and system organ classes) matching a few letters, with the number of reports that list each | `search_reaction_terms(query="infarct")` lists Myocardial infarction (9,529 reports) first, and `search_reaction_terms(query="diarrhea")` finds Diarrhoea |
| `summarize_reports` | The number of reports for one or more brand names or ingredients, the duplicate counts, and breakdowns by year, seriousness, outcome, sex, age group, report source, report type, reporter type and serious criteria | `summarize_reports(brand_names=["GRAVOL"])` gives 615 reports, 184 flagged as duplicates, 464 with each group of duplicates counted once; `summarize_reports(ingredients=["warfarin"])` gives 3,258 reports |
| `top_reactions` | The reaction terms (MedDRA preferred terms or system organ classes) listed most often in those reports, as report counts | `top_reactions(brand_names=["GRAVOL"], limit=5)` starts with Nausea (183 reports) and Fatigue (150) |
| `products_for_reaction` | The brand names or ingredients named most often in reports of a reaction, as report counts | `products_for_reaction(reaction_terms=["Serotonin syndrome"], group_by="ingredient", limit=5)` starts with paroxetine (117 reports) |
| `get_report` | One report: patient, seriousness, outcome, every product with its role, dose, route and indications, reaction terms, linked and duplicate reports, literature references and a link to the report on Health Canada's site | `get_report(report_number="000000028")` |
| `database_status` | The extract the local database holds, whether Health Canada has published a newer one, the load checks, and build progress | `database_status()` |

All counting tools accept the same filters: `date_from` and `date_to` (2019, 2019-06 or 2019-06-30), `date_basis` (`initial` received date by default, or `latest`), `seriousness`, `sex`, `age_from` and `age_to`, and `role`. `summarize_reports` and `products_for_reaction` also take `reaction_terms`, which are exact MedDRA preferred terms or system organ classes in British spelling, as `search_reaction_terms` returns them. A tool refuses an argument it does not have, a date that is not a calendar date and a reaction term it does not know, and the error names the accepted arguments, the accepted date forms or the closest terms.

### How reports are counted

The rules follow Health Canada's online search and were checked against it (see [docs/validation.md](docs/validation.md)):

- A report counts for a product when it names the product as suspect. `role` can also be `suspect_or_interacting`, `concomitant` or `any`.
- A brand name selects every product record with exactly that name. Longer brand names can contain it: OZEMPIC has 310 reports, and eight longer names such as "OZEMPIC MULTIDOSE PREFILLED PEN DISPENSES 1MG DOSE" bring the total to 1,250. The answer lists such names with their counts under `selection.brand_names_containing`, so that you can add the ones you want.
- An active ingredient selects reports by product name, as Health Canada's search does: a report counts when the name of a suspect product on the report, written in capitals, is the name of a product record that lists the ingredient. Product records with the same name can list different ingredients, so the count includes every report that names a product with such a name. The 77 reports for cefodizime all name CEFOTAXIME, because one product record called CEFOTAXIME lists cefodizime, and the 4,843 reports for vitamin d include 952 that name ACTONEL and 928 that name SYNTHROID. `selection.product_names` in each answer shows the product names behind a count and how many of the counted reports name each.
- A report counts only when it has at least one reaction term, as in Health Canada's search. In the 2026-08-31 extract 587 reports have no reaction term, and 578 of them name a suspect product; `get_report` still returns them.
- Years and date filters use the initial received date unless `date_basis="latest"`. Three reports in the 2026-08-31 extract have no initial received date. They are left out when reports are counted by that date, as in Health Canada's search, and a note in the answer says how many were left out.
- An age filter keeps the reports whose age lies in the range, and a note gives the number of reports left out because they have no age. Health Canada's search shows the same counts for a range with both ends. When its upper limit is left at "All", it adds the reports without an age: it shows 149 reports for GRAVOL from 66, where `age_from=66` gives 69 and the note names the other 80.
- Duplicate reports (the same patient and event reported by more than one source) are counted separately, as Health Canada counts them. `summarize_reports` also says how many of the reports carry a duplicate link and how many remain when each group of linked duplicates counts once.
- Age groups are Health Canada's: neonate, infant, child, adolescent, adult (18 to 65 years inclusive) and elderly.

## Evaluation

[health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) measured how often a general-purpose agent answers factual questions about these data correctly. Claude Sonnet 5.5 in Claude Code answered 60 questions, drawn at random from five sources, three times each in three conditions: with no tools, with web search and page fetching, and with this server together with who-europe-mcp and nci60-mcp (540 sessions on 2026-12-08 and 2026-12-09). The design and the rules for drawing the questions were committed before the draw, and every expected answer was computed by separate code that does not import the servers. Over all 60 questions the agent was correct in 169 of 180 runs with the servers, 44 of 180 with web access and 10 of 180 with no tools, and in no condition did its final ANSWER line give a value for one of the 7 questions whose data do not exist.

On the 15 Canada Vigilance questions the agent was correct in 36 of 45 runs with the servers, 3 of 45 with web access and 3 of 45 with no tools. With the servers every run was correct on the brand-name counts, the counts of serious reports, the most frequent reactions of a product, the product named most often for a reaction and the question about data that do not exist. The 9 runs that were not correct come from three of the four questions about an active ingredient, and each of these questions got the same number in all three runs: 2,908 reports against 2,909 for trastuzumab, 234 against 267 for camellia sinensis dry leaf, and 29 against 30 for aesculus hippocastanum extract. The expected answers are the counts that Health Canada's online search shows. The evaluation ran on version 0.1.2, and versions up to 0.1.3 counted the reports for an active ingredient by a rule that differs from the one of Health Canada's search. Version 0.1.4 uses the rule that reproduces the search and returns 2,909, 267 and 30 for these three ingredients (see "The active-ingredient rule" in [docs/validation.md](docs/validation.md)). The evaluation has not been run again on 0.1.4, so its results stay as they are. The run records, the scores and the limits of the evaluation are in [RESULTS.md](https://github.com/IskakovDamir/health-mcp-eval/blob/main/RESULTS.md).

## Data source, licence and citation

Health Canada, Canada Vigilance Adverse Reaction Online Database, data extract: https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/canada-vigilance-online-database-data-extract.html. Health Canada updates the extract monthly.

The data are published under the Open Government Licence - Canada (https://open.canada.ca/en/open-government-licence-canada), according to the open.canada.ca record `9cbaef00-b52c-4a70-9fed-d9aa8263ab74`. Contains information licensed under the Open Government Licence - Canada. Health Canada provides the data on the understanding that they are referenced and used together with its caveat: https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/medeffect-canada-caveat-privacy-statement-interpretation-data-extract-vigilance-adverse-reaction-online-database.html

Every response fills in a citation of this form: Health Canada. Canada Vigilance Adverse Reaction Online Database, data extract with data to 2026-08-31. Ottawa: Health Canada. Accessed 8 December 2026. (URL of the extract page). The access date is the day the server downloaded the extract. For a database built with `build --from-file` the citation gives the day of the build and says that the database was built from a local file.

The test fixtures in `tests/fixtures` are a 102-report subset of the 2026-08-31 extract, copied byte for byte under the same licence; [tests/fixtures/README.md](tests/fixtures/README.md) explains how they were chosen. The code is under the MIT licence.

## Caveats and limits

- Report counts are not incidence, prevalence or risk, and they must not be used to compare products. The database holds only a small share of reports about vaccines, most of which go to the Canadian Adverse Events Following Immunization Surveillance System.
- Only the latest version of each report is in the extract. Health Canada notes that not all duplicate reports can be detected.
- The extract's ingredient list mixes synonyms of one ingredient (for example infliximab and "infliximab, ca2 igg") with the ingredients of combination products, and about a third of the product records list no ingredient at all. For a selection by brand name, `summarize_reports` therefore gives the number of matched products that list more than one ingredient name as an upper bound on combination products. `products_for_reaction` with `group_by="ingredient"` puts ingredient names that select the same product names into one row and lists the other names in `names_with_same_products`.
- A count for an active ingredient follows the product names, as Health Canada's search does, and so it can include reports about products that only share a name with a product listing the ingredient (see "How reports are counted"). Read `selection.product_names` before you describe such a count.
- Most rows of the extract's literature reference file hold the letter N or Y in place of a citation. Health Canada's description of the extract does not explain the letters, so `get_report` returns citations in `literature_references` and the letter, unchanged, in `literature_reference_flag`.
- The six serious criteria (death, life threatening, hospitalization, disability, congenital anomaly, other medically important condition) are coded 1 and 2 in the extract, and Health Canada's online database does not display them. The server reads 1 as yes and 2 as no: in the 2026-08-31 extract, 93,712 of the 94,155 reports coded 1 for death have the outcome Fatal. Older reports often leave all six blank.
- Only the English text columns are loaded; the extract repeats every label in French.
- The server checks Health Canada for a newer extract at most once a day and says so in the `source` block. It does not rebuild on its own; run `uvx canada-vigilance-mcp build` (or `canada-vigilance-mcp build` after `pip install`) to update.
- The build asks for 3 GB of free disk space: the download takes 365 MB and the database about 1.65 GB, and an update keeps the previous database until the new one is complete. Set `CANADA_VIGILANCE_MCP_CACHE_DIR` to use a folder on another disk.

## Related work

`maplestats-mcp` (https://github.com/dsanchezp18/maplestats-mcp) already offers Canada Vigilance tools in its `health_products/vigilance` module: it fetches single reports through Health Canada's REST API and searches the reactions file of the monthly extract. This server focuses on counts and trends by product and active ingredient, which need the whole extract in a local database. Health Canada's own online search (https://cvp-pcv.hc-sc.gc.ca/arq-rei/?lang=eng) answers the same questions for people; this server makes them available to agents with the extract and the rules stated in every answer.

## Development

```bash
git clone https://github.com/IskakovDamir/canada-vigilance-mcp
cd canada-vigilance-mcp
uv venv && uv pip install -e ".[test]"
uv run pytest                # offline tests against the fixture subset
uv run pytest --live         # also run the live checks against your built database
uvx ruff check . && uvx ruff format --check .
```

The offline tests build a database from the fixtures and never touch the network. The live tests use the database in your user cache folder (on macOS `~/Library/Caches/canada-vigilance-mcp`), or in `CANADA_VIGILANCE_MCP_CACHE_DIR` when you set it, and they download nothing themselves. Those that repeat the counts of [docs/validation.md](docs/validation.md) skip themselves when the database holds an extract other than the one the counts were read on. The others check the build, the load checks and a few well-known names on any extract, and a weekly workflow runs them after building the database from the extract that Health Canada serves that week.

## How AI was used

This project was built with Claude Code, an AI coding agent made by Anthropic. Claude Code wrote most of the code and of the documentation. Damir Iskakov set the question, chose the sources, made the main design decisions, approved every release and is responsible for the content. Separate Claude agents that had not seen the reasoning behind the work reviewed it, and the changelog records what they found. No human expert has reviewed this work yet.

## Licence

MIT, see `LICENSE`. The data belong to Health Canada and are subject to the Open Government Licence - Canada and the caveat above.
