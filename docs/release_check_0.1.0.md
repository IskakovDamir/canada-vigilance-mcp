# Release check: 0.1.0

Checked 2026-12-08 (2026-12-08T16:15:28+00:00) on macOS after the release workflow published 0.1.0 to PyPI.

- `uvx --refresh --from canada-vigilance-mcp==0.1.0 canada-vigilance-mcp` started the server from PyPI, and an MCP client called every tool once with the arguments below.
- `uv pip install canada-vigilance-mcp==0.1.0` into a fresh Python 3.12 virtual environment installed version 0.1.0, and the `canada-vigilance-mcp` command ran.
- Data caches on this machine were already filled by earlier development runs, so the check covers the published package and not a first download.

| Tool | Arguments | Result | Source block |
|---|---|---|---|
| `database_status` | `{}` | answered | yes |
| `search_products` | `{"query": "adalimumab", "limit": 3}` | answered | yes |
| `summarize_reports` | `{"ingredients": ["ADALIMUMAB"]}` | answered | yes |
| `top_reactions` | `{"ingredients": ["ADALIMUMAB"], "limit": 3}` | answered | yes |
| `products_for_reaction` | `{"reaction_terms": ["Anaphylactic reaction"], "limit": 3}` | answered | yes |
| `get_report` | `{"report_number": "000136147"}` | answered | yes |
