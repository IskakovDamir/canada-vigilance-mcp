# Release check: 0.1.3

Checked 2026-12-09 on macOS after the release workflow published 0.1.3 to PyPI (wheel uploaded 2026-12-09T16:03:53Z) and the registry workflow listed `io.github.IskakovDamir/canada-vigilance-mcp` 0.1.3 as the latest active version in the official MCP registry.

0.1.3 changes the README only, so the package description on PyPI now has the Evaluation section; the code is the code of 0.1.2.

`uvx --refresh --from canada-vigilance-mcp==0.1.3 canada-vigilance-mcp` started the server from PyPI (installed version 0.1.3) on the database built from the extract with data to 2026-08-31, and an MCP client called each of the six tools once with the arguments of the 0.1.2 release check. Every call answered without an error and carried a `source` block; `summarize_reports` for tranylcypromine still gives the 197 reports that Health Canada's online search shows.
