# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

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
