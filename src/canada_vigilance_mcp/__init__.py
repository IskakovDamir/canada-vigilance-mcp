from importlib.metadata import version

from canada_vigilance_mcp.main import run_app
from canada_vigilance_mcp.mcp import mcp

__version__ = version("canada_vigilance_mcp")

__all__ = [
    "mcp",
    "run_app",
    "__version__"
]


if __name__ == "__main__":
    run_app()
