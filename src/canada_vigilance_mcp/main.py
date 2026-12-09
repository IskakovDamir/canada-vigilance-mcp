import json
import sys
import time
from pathlib import Path

import click

from .tools import *  # noqa: F403 import all tools to register them


@click.group(
    name="canada-vigilance-mcp",
    invoke_without_command=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.option(
    "-t",
    "--transport",
    "transport",
    type=click.Choice(["stdio", "streamable-http"]),
    default="stdio",
    envvar="MCP_TRANSPORT",
    help="MCP transport. Defaults to 'stdio'.",
)
@click.option("-p", "--port", "port", type=int, default=8000, envvar="MCP_PORT", help="Port for streamable HTTP.")
@click.option(
    "--host", "hostname", type=str, default="127.0.0.1", envvar="MCP_HOSTNAME", help="Host for streamable HTTP."
)
@click.option("-v", "--version", "version", is_flag=True, help="Print the package version and exit.")
@click.pass_context
def run_app(
    ctx: click.Context, transport: str = "stdio", port: int = 8000, hostname: str = "127.0.0.1", version: bool = False
) -> None:
    """Run the MCP server "canada-vigilance-mcp" over stdio (default) or streamable HTTP.

    Use the `build` command to download Health Canada's extract and build the local database ahead of time.
    """
    if version:
        from canada_vigilance_mcp import __version__

        click.echo(__version__)
        sys.exit(0)
    if ctx.invoked_subcommand is not None:
        return

    from canada_vigilance_mcp.mcp import mcp

    if transport == "streamable-http":
        mcp.run(transport="streamable-http", host=hostname, port=port)
    else:
        mcp.run(transport="stdio")


@run_app.command(name="build")
@click.option("--force", is_flag=True, help="Rebuild even if the database matches Health Canada's current extract.")
@click.option("--keep-zip", is_flag=True, help="Keep the downloaded ZIP in the cache folder after the build.")
@click.option(
    "--from-file",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Build from a ZIP you downloaded yourself instead of downloading it.",
)
def build_command(force: bool, keep_zip: bool, from_file: Path | None) -> None:
    """Download the Canada Vigilance extract and build the local SQLite database."""
    import threading

    from canada_vigilance_mcp._database import BuildStatus, build, cache_dir

    status = BuildStatus(stage="starting")
    result: dict = {}

    def work() -> None:
        try:
            result["meta"] = build(force=force, keep_zip=keep_zip, from_file=from_file, status=status)
        except Exception as exc:  # noqa: BLE001 - shown to the user below
            result["error"] = exc

    click.echo(f"Cache folder: {cache_dir()}")
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    last = ""
    while thread.is_alive():
        line = status.describe()
        if line != last:
            click.echo(f"  {line}")
            last = line
        time.sleep(1.0)
    if "error" in result:
        raise click.ClickException(str(result["error"]))
    meta = result["meta"]
    rows = meta["load_checks"]["rows"]
    click.echo(f"{status.describe()}.")
    click.echo(
        f"Extract {meta['extract_name']} (data to {meta['extract_date']}): {rows['reports']:,} reports, "
        f"{rows['report_drug']:,} report-product rows, {rows['reactions']:,} reactions."
    )


@run_app.command(name="status")
def status_command() -> None:
    """Show the extract date, build date and load checks of the local database."""
    from canada_vigilance_mcp._database import built_by_another_version, current_meta, database_path, freshness
    from canada_vigilance_mcp._source import BUILD_COMMAND

    meta = current_meta()
    if meta is None:
        if built_by_another_version():
            click.echo(
                f"The database at {database_path()} was built by an earlier version of this package and has to be "
                f"rebuilt. Run {BUILD_COMMAND}."
            )
        else:
            click.echo(f"No database at {database_path()}. Run {BUILD_COMMAND}.")
        sys.exit(1)
    shown = {k: meta.get(k) for k in ("extract_name", "extract_date", "source_last_modified", "built_at")}
    shown["database"] = str(database_path())
    shown["last_check_for_newer_extract"] = freshness()
    shown["load_checks"] = meta.get("load_checks")
    click.echo(json.dumps(shown, indent=2))


if __name__ == "__main__":
    run_app()
