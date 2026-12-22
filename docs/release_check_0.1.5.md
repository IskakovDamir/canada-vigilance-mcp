# Release check, 0.1.5

0.1.5 changes no code, so this check confirms that the published package is the one built from the release commit and answers as 0.1.4 did.

- The GitHub release `v0.1.5` targets `fc15d96` (`chore: release 0.1.5`), on which lint, the offline tests and the build check passed. The release workflow uploaded the wheel to PyPI at 2026-12-22T06:16:09Z and the sdist at 06:16:10Z through trusted publishing, and the registry workflow published 0.1.5 to the official MCP registry at 06:16:28Z, where it is the latest version.
- `uvx --refresh --from canada-vigilance-mcp==0.1.5 canada-vigilance-mcp` started the server from PyPI on the database built from the extract with data to 2026-08-31. The server reported version 0.1.5 in its initialize answer and listed seven tools: `search_products`, `search_reaction_terms`, `get_report`, `database_status`, `summarize_reports`, `top_reactions` and `products_for_reaction`.
- `database_status` answered ready, with the extract `cvponline_extract_20260831.zip` and its load checks.
- `summarize_reports(ingredients=["warfarin"])` gave 3,258 reports, the count that Health Canada's online search gives and that `docs/validation.md` records.
- Before the release, the 144 offline tests passed (67 live tests skipped) and `ruff check` and `ruff format --check` were clean.
