# Contributing to canada-vigilance-mcp

Reports and pull requests are welcome. This file says what helps most and how to work on the code.

## Reporting a problem

Open an issue at https://github.com/IskakovDamir/canada-vigilance-mcp/issues. The most useful report is a number that differs from Health Canada's own online search: give the tool, the arguments, the answer you got, the value you expected and where that value can be seen (the search at https://cvp-pcv.hc-sc.gc.ca/arq-rei/?lang=eng with the same product, dates and filters). For any other problem, include the version (`pip show canada-vigilance-mcp`), your Python version and the full error text.

## Proposing a change

For a new tool or a change in what an existing tool returns, open an issue first and describe the question an agent or a person cannot answer today. Small fixes can go straight to a pull request.

## Working on the code

```bash
git clone https://github.com/IskakovDamir/canada-vigilance-mcp
cd canada-vigilance-mcp
uv venv && uv pip install -e ".[test]"
uv run pytest
uvx ruff check . && uvx ruff format --check .
```

The offline tests run on fixtures and need no network. `uv run pytest --live` also checks the counts of `docs/validation.md` against the database in your user cache folder, which `uv run canada-vigilance-mcp build` creates. Set `CANADA_VIGILANCE_MCP_CACHE_DIR` to keep downloads and caches in a folder of your choice; the live tests then use the database in that folder.

## What every change has to keep

- Counts follow the rules of Health Canada's online search. A change to a counting rule needs a check against that search, recorded in `docs/validation.md`.
- No answer may word a count of reports as a rate, a risk or an incidence, and every answer carries Health Canada's caveat.
- Every tool has type hints, and every answer carries a `source` block that names the source, the retrieval time and the caveats the source attaches to its data.
- A bug fix comes with a test on the fixtures that fails without the fix, and a count read from Health Canada's search comes with a live test.
- No data files are added to the package. Fixtures stay small and their origin is described next to them.

## Commits and releases

Commit messages follow Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`, `refactor:`), one logical change per commit. Every user-visible change gets a line in `CHANGELOG.md`. Versions follow semantic versioning, and releases are published to PyPI by the maintainer through the release workflow.

## Licence

The code is under the MIT licence, and contributions are accepted under the same licence.
