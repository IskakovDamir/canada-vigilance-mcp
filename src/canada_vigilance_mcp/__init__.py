from importlib.metadata import version

from canada_vigilance_mcp.main import run_app
from canada_vigilance_mcp.mcp import mcp

__version__ = version("canada-vigilance-mcp")

__all__ = ["mcp", "run_app", "__version__"]
