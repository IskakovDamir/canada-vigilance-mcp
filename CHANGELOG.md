# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## 0.1.0 (first release)

- Builds a local SQLite database from Health Canada's Canada Vigilance Adverse Reaction Online Database extract on the user's machine, in the background on first use, with a `build` and a `status` command.
- Tools: `search_products`, `summarize_reports`, `top_reactions`, `products_for_reaction`, `get_report` and `database_status`.
- Counts follow Health Canada's own search rules (suspect products only, brand and ingredient matching, initial received date, age groups), and match Health Canada's online search in all seven validation cases in `docs/validation.md`; duplicates are counted as Health Canada counts them, with the collapsed count beside them.
- Every answer carries Health Canada's caveat that report counts cannot be used to estimate incidence or risk.
