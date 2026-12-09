# Release check: 0.1.4

Checked 2026-12-09 on macOS after the release workflow published 0.1.4 to PyPI (wheel uploaded 2026-12-09T19:03:53Z) and the registry workflow listed `io.github.IskakovDamir/canada-vigilance-mcp` 0.1.4 as the latest active version in the official MCP registry.

`uvx --refresh --from canada-vigilance-mcp==0.1.4 canada-vigilance-mcp` started the server from PyPI (installed version 0.1.4, which the server also reports in its initialize answer) on a database built with the new schema from the extract with data to 2026-08-31, and an MCP client called each of the seven tools once. Every call answered without an error and carried a `source` block.

| Tool | Arguments | Result |
|---|---|---|
| `database_status` | `{}` | answered |
| `search_products` | `{"query": "parnate"}` | answered |
| `summarize_reports` | `{"ingredients": ["warfarin"]}` | 3,258 reports, the number Health Canada's online search shows (0.1.3 gave 2,063) |
| `summarize_reports` | `{"ingredients": ["trastuzumab"]}` | 2,909, as in Health Canada's search (0.1.3 gave 2,908) |
| `summarize_reports` | `{"ingredients": ["camellia sinensis dry leaf"]}` | 267, as in Health Canada's search (0.1.3 gave 234) |
| `summarize_reports` | `{"brand_names": ["GRAVOL"]}` | 615, unchanged |
| `top_reactions` | `{"brand_names": ["GRAVOL"], "limit": 3}` | answered |
| `products_for_reaction` | `{"reaction_terms": ["Serotonin syndrome"], "limit": 3}` | answered |
| `search_reaction_terms` | `{"query": "diarrhea"}` | answered |
| `get_report` | `{"report_number": "000099507"}` | answered |

The live tests (67, including every count of `docs/validation.md`) passed on the same code and database before the release.
