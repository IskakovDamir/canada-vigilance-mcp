# Release check: 0.1.2

Checked 2026-12-09 on macOS after the release workflow published 0.1.2 to PyPI (wheel uploaded 2026-12-08T21:59:43Z) and the registry workflow listed `io.github.IskakovDamir/canada-vigilance-mcp` 0.1.2 as the latest active version in the official MCP registry.

`uvx --from canada-vigilance-mcp==0.1.2 canada-vigilance-mcp` started the server from PyPI on the database built from the extract with data to 2026-08-31, and an MCP client called every tool once. Every call answered without an error and carried a `source` block.

| Tool | Arguments | Result |
|---|---|---|
| `database_status` | `{}` | answered |
| `search_products` | `{"query": "parnate"}` | PARNATE, 187 reports as suspect |
| `summarize_reports` | `{"ingredients": ["tranylcypromine"]}` | 197 reports, the number Health Canada's online search shows (0.1.1 gave 198) |
| `top_reactions` | `{"brand_names": ["GRAVOL"], "limit": 3}` | Nausea 183, Fatigue 150, Vomiting 118 |
| `products_for_reaction` | `{"reaction_terms": ["Serotonin syndrome"], "limit": 3}` | answered |
| `get_report` | `{"report_number": "000099507"}` | the report with its 3 products and no reaction term, which the counts now leave out |

The live tests (`uv run pytest --live`, 11 counts checked against Health Canada's search) passed on the same code before the release.

Correction of 2026-12-09: the 11 live tests of that version were 10 counts read from Health Canada's search and one test of the duplicate counts for GRAVOL (184 reports flagged, 464 with each group counted once), which come from the extract and which the search does not show.
