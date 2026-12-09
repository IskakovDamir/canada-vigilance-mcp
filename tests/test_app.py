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


async def test_server_reports_its_version_and_marks_every_tool_read_only():
    # Before 0.1.4 the initialize answer carried an empty version and no tool had annotations.
    async with Client(canada_vigilance_mcp.mcp) as client:
        assert client.server_info.name == "canada-vigilance-mcp"
        assert client.server_info.version == canada_vigilance_mcp.__version__ != ""
        tools = (await client.list_tools()).tools
    assert len(tools) == 7
    for tool in tools:
        assert tool.annotations is not None and tool.annotations.read_only_hint is True, tool.name


async def test_choice_arguments_are_enumerations_in_the_tool_schemas():
    async with Client(canada_vigilance_mcp.mcp) as client:
        schemas = {t.name: t.input_schema["properties"] for t in (await client.list_tools()).tools}
        bad = await client.call_tool("search_products", {"query": "gravol", "search_by": "atc"})
    assert bad.is_error and "search_by" in bad.content[0].text
    assert schemas["search_products"]["search_by"]["enum"] == ["brand_name", "ingredient"]
    assert schemas["search_products"]["match"]["enum"] == ["contains", "begins_with"]
    assert schemas["search_reaction_terms"]["match"]["enum"] == ["contains", "begins_with"]
    assert schemas["search_reaction_terms"]["level"]["enum"] == ["any", "preferred_term", "system_organ_class"]
    assert schemas["top_reactions"]["level"]["enum"] == ["preferred_term", "system_organ_class"]
    assert schemas["products_for_reaction"]["group_by"]["enum"] == ["brand_name", "ingredient"]
    assert schemas["summarize_reports"]["role"]["enum"] == ["suspect", "suspect_or_interacting", "concomitant", "any"]


def test_cli_build_from_a_local_file_and_status(tmp_path, health_canada):
    from click.testing import CliRunner

    from canada_vigilance_mcp.main import run_app

    local = tmp_path / "extract_extrait.zip"
    local.write_bytes(health_canada.body)
    runner = CliRunner()
    result = runner.invoke(run_app, ["build", "--from-file", str(local)])
    assert result.exit_code == 0, result.output
    assert "data to 2026-08-31): 102 reports" in result.output
    # Before 0.1.4 the first progress line of a build was "not started".
    assert "not started" not in result.output
    status = runner.invoke(run_app, ["status"])
    assert status.exit_code == 0
    assert '"extract_date": "2026-08-31"' in status.output


def test_cli_dash_h_shows_help_and_host_keeps_its_long_option():
    # Before 0.1.4 -h was the short form of --host, so `canada-vigilance-mcp -h` ended with an error.
    from click.testing import CliRunner

    from canada_vigilance_mcp.main import run_app

    runner = CliRunner()
    for arguments in (["-h"], ["--help"], ["build", "-h"]):
        result = runner.invoke(run_app, arguments)
        assert result.exit_code == 0, result.output
        assert result.output.startswith("Usage:")
    assert "--host TEXT" in runner.invoke(run_app, ["-h"]).output
    version = runner.invoke(run_app, ["--host", "0.0.0.0", "--version"])
    assert version.exit_code == 0 and version.output.strip()


def test_cli_status_without_a_database():
    from click.testing import CliRunner

    from canada_vigilance_mcp.main import run_app

    result = CliRunner().invoke(run_app, ["status"])
    assert result.exit_code == 1
    assert "Run `uvx canada-vigilance-mcp build` (or `canada-vigilance-mcp build` after `pip install`)" in result.output
