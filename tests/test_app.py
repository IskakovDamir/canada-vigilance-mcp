from mcp.client import Client

import canada_vigilance_mcp


def test_package_has_version():
    assert canada_vigilance_mcp.__version__ is not None


async def test_server_lists_the_tools():
    async with Client(canada_vigilance_mcp.mcp) as client:
        names = {t.name for t in (await client.list_tools()).tools}
    assert names == {
        "database_status",
        "get_report",
        "products_for_reaction",
        "search_products",
        "search_reaction_terms",
        "summarize_reports",
        "top_reactions",
    }


def test_cli_build_from_a_local_file_and_status(tmp_path, health_canada):
    from click.testing import CliRunner

    from canada_vigilance_mcp.main import run_app

    local = tmp_path / "extract_extrait.zip"
    local.write_bytes(health_canada.body)
    runner = CliRunner()
    result = runner.invoke(run_app, ["build", "--from-file", str(local)])
    assert result.exit_code == 0, result.output
    assert "data to 2026-08-31): 99 reports" in result.output
    status = runner.invoke(run_app, ["status"])
    assert status.exit_code == 0
    assert '"extract_date": "2026-08-31"' in status.output


def test_cli_status_without_a_database():
    from click.testing import CliRunner

    from canada_vigilance_mcp.main import run_app

    result = CliRunner().invoke(run_app, ["status"])
    assert result.exit_code == 1
    assert "Run `uvx canada-vigilance-mcp build` (or `canada-vigilance-mcp build` after `pip install`)" in result.output
