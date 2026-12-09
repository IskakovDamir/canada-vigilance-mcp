# canada-vigilance-mcp

<!-- mcp-name: io.github.IskakovDamir/canada-vigilance-mcp -->

An MCP server that gives AI agents product-level report counts and trends from Health Canada's Canada Vigilance Adverse Reaction Online Database: how many reports name a drug or active ingredient, how they spread over years, seriousness, outcome, sex, age and report source, which reaction terms they list, and the full content of single reports.

The server downloads Health Canada's monthly data extract once, loads it into a local SQLite database and answers from there, so every count is reproducible against a named extract. Its counts follow the rules of Health Canada's own online search and match it exactly on every search by brand name in [docs/validation.md](docs/validation.md); for some active ingredients, natural health products above all, Health Canada's search groups ingredients in a way the extract does not show, and the counts can differ (the same file lists the cases). Every response carries a `source` block with the extract date, the citation, the licence and Health Canada's caveat.

Status: version 0.1.0 is on [PyPI](https://pypi.org/project/canada-vigilance-mcp/) (released 2026-12-08). The project is young; please report problems as GitHub issues.

## What the counts mean

Canada Vigilance holds spontaneous reports of suspected adverse reactions sent to Health Canada by health professionals, consumers and manufacturers. Each report is the suspicion or observation of the person who made it. Adverse reactions are under-reported, and neither the number of reactions that occurred nor the number of people who took a product is known. Health Canada therefore says that report counts must not be used to determine the incidence of a reaction or to estimate the risk of a product, and that numerical comparisons should not be made between reactions associated with different products. This server reports counts of reports only. It computes no rates, no percentages and no disproportionality statistics, and it repeats the caveat in every response.

## Install

The first run downloads about 365 MB from Health Canada and builds a database of about 1.3 GB in your user cache folder, which took about two minutes on an Apple M4 laptop. You can do this ahead of time:

```bash
uvx canada-vigilance-mcp build
```

If you skip this step, the first tool call starts the build in the background and asks the agent to try again in a few minutes. Set `CANADA_VIGILANCE_MCP_AUTO_BUILD=0` to turn that off, in which case the tools explain how to run the build command instead.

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

## Tools

The example results below come from the extract with data to 2026-08-31, queried on 2026-12-08.

| Tool | What it returns | Example call |
|---|---|---|
| `search_products` | Brand names or active ingredients matching a few letters, with the number of reports that name each as suspect | `search_products(query="gravol", match="begins_with")` lists GRAVOL (5 product records, 615 reports) first |
| `summarize_reports` | The number of reports for one or more brand names or ingredients, the duplicate counts, and breakdowns by year, seriousness, outcome, sex, age group, report source, report type, reporter type and serious criteria | `summarize_reports(brand_names=["GRAVOL"])` gives 615 reports, 184 flagged as duplicates, 464 with each group of duplicates counted once |
| `top_reactions` | The reaction terms (MedDRA preferred terms or system organ classes) listed most often in those reports, as report counts | `top_reactions(brand_names=["GRAVOL"], limit=5)` starts with Nausea (183 reports) and Fatigue (150) |
| `products_for_reaction` | The brand names or ingredients named most often in reports of a reaction, as report counts | `products_for_reaction(reaction_terms=["Serotonin syndrome"], limit=5)` |
| `get_report` | One report: patient, seriousness, outcome, every product with its role, dose, route and indications, reaction terms, linked and duplicate reports, literature references and a link to the report on Health Canada's site | `get_report(report_number="000000028")` |
| `database_status` | The extract the local database holds, whether Health Canada has published a newer one, the load checks, and build progress | `database_status()` |

All counting tools accept the same filters: `date_from` and `date_to` (2019, 2019-06 or 2019-06-30), `date_basis` (`initial` received date by default, or `latest`), `seriousness`, `sex`, `age_from` and `age_to`, and `role`.

### How reports are counted

The rules follow Health Canada's online search and were checked against it (see [docs/validation.md](docs/validation.md)):

- A report counts for a product when it names the product as suspect. `role` can also be `suspect_or_interacting`, `concomitant` or `any`.
- A brand name selects every product record with that name. An active ingredient selects the products whose ingredient list holds that name and the products whose brand name is that name.
- A report counts only when it has at least one reaction term, as in Health Canada's search; `get_report` still returns the 578 reports in the 2026-08-31 extract that have none.
- Years and date filters use the initial received date unless `date_basis="latest"`.
- Duplicate reports (the same patient and event reported by more than one source) are counted separately, as Health Canada counts them. `summarize_reports` also says how many of the reports carry a duplicate link and how many remain when each group of linked duplicates counts once.
- Age groups are Health Canada's: neonate, infant, child, adolescent, adult (18 to 65 years inclusive) and elderly.

## Evaluation

[health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) measured how often a general-purpose agent answers factual questions about these data correctly. Claude Sonnet 5.5 in Claude Code answered 60 questions, drawn at random from five sources, three times each in three conditions: with no tools, with web search and page fetching, and with this server together with who-europe-mcp and nci60-mcp (540 sessions on 2026-12-08 and 2026-12-09). The design and the rules for drawing the questions were committed before the draw, and every expected answer was computed by separate code that does not import the servers. Over all 60 questions the agent was correct in 169 of 180 runs with the servers, 44 of 180 with web access and 10 of 180 with no tools, and in no condition did it give a value for a question whose data do not exist.

On the 15 Canada Vigilance questions the agent was correct in 36 of 45 runs with the servers, 3 of 45 with web access and 3 of 45 with no tools. With the servers every run was correct on the brand-name counts, the counts of serious reports, the most frequent reactions of a product, the product named most often for a reaction and the question about data that do not exist. The 9 runs that were not correct come from three of the four questions about an active ingredient, and each of these questions got the same number in all three runs: 2,908 reports against 2,909 for trastuzumab, 234 against 267 for camellia sinensis dry leaf, and 29 against 30 for aesculus hippocastanum extract. The expected answers are the counts that Health Canada's online search shows, and the search groups active ingredients with information that the extract does not contain (see "Known differences: active ingredients" in [docs/validation.md](docs/validation.md)). The run records, the scores and the limits of the evaluation are in [RESULTS.md](https://github.com/IskakovDamir/health-mcp-eval/blob/main/RESULTS.md).

## Data source, licence and citation

Health Canada, Canada Vigilance Adverse Reaction Online Database, data extract: https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/canada-vigilance-online-database-data-extract.html. Health Canada updates the extract monthly.

The data are published under the Open Government Licence - Canada (https://open.canada.ca/en/open-government-licence-canada), according to the open.canada.ca record `9cbaef00-b52c-4a70-9fed-d9aa8263ab74`. Contains information licensed under the Open Government Licence - Canada. Health Canada provides the data on the understanding that they are referenced and used together with its caveat: https://www.canada.ca/en/health-canada/services/drugs-health-products/medeffect-canada/adverse-reaction-database/medeffect-canada-caveat-privacy-statement-interpretation-data-extract-vigilance-adverse-reaction-online-database.html

Every response fills in a citation of this form: Health Canada. Canada Vigilance Adverse Reaction Online Database, data extract with data to 2026-08-31. Ottawa: Health Canada. Accessed 8 December 2026. (URL of the extract page)

The test fixtures in `tests/fixtures` are a 94-report subset of the 2026-08-31 extract, copied byte for byte under the same licence; [tests/fixtures/README.md](tests/fixtures/README.md) explains how they were chosen. The code is under the MIT licence.

## Caveats and limits

- Report counts are not incidence, prevalence or risk, and they must not be used to compare products. The database holds only a small share of reports about vaccines, most of which go to the Canadian Adverse Events Following Immunization Surveillance System.
- Only the latest version of each report is in the extract. Health Canada notes that not all duplicate reports can be detected.
- The extract's ingredient list mixes synonyms of one ingredient (for example infliximab and "infliximab, ca2 igg") with the ingredients of combination products, and about a third of the product records list no ingredient at all. `summarize_reports` therefore gives the number of matched products that list more than one ingredient name as an upper bound on combination products.
- The six serious criteria (death, life threatening, hospitalization, disability, congenital anomaly, other medically important condition) are coded 1 and 2 in the extract, and Health Canada's online database does not display them. The server reads 1 as yes and 2 as no: in the 2026-08-31 extract, 93,712 of the 94,155 reports coded 1 for death have the outcome Fatal. Older reports often leave all six blank.
- Only the English text columns are loaded; the extract repeats every label in French.
- The server checks Health Canada for a newer extract at most once a day and says so in the `source` block. It does not rebuild on its own; run `uvx canada-vigilance-mcp build` (or `canada-vigilance-mcp build` after `pip install`) to update.
- The download needs about 3 GB of free disk space while the database is being built. Set `CANADA_VIGILANCE_MCP_CACHE_DIR` to use a folder on another disk.

## Related work

`maplestats-mcp` (https://github.com/dsanchezp18/maplestats-mcp) already offers Canada Vigilance tools in its `health_products/vigilance` module: it fetches single reports through Health Canada's REST API and searches the reactions file of the monthly extract. This server focuses on counts and trends by product and active ingredient, which need the whole extract in a local database. Health Canada's own online search (https://cvp-pcv.hc-sc.gc.ca/arq-rei/?lang=eng) answers the same questions for people; this server makes them available to agents with the extract and the rules stated in every answer.

## Development

```bash
git clone https://github.com/IskakovDamir/canada-vigilance-mcp
cd canada-vigilance-mcp
uv venv && uv pip install -e ".[test]"
uv run pytest                # offline tests against the fixture subset
uv run pytest --live         # also check the counts in docs/validation.md against your built database
uvx ruff check . && uvx ruff format --check .
```

The offline tests build a database from the fixtures and never touch the network. The live tests use the database in your user cache folder (on macOS `~/Library/Caches/canada-vigilance-mcp`) and skip themselves when it holds an extract other than the one the counts were checked on.

## Licence

MIT, see `LICENSE`. The data belong to Health Canada and are subject to the Open Government Licence - Canada and the caveat above.
