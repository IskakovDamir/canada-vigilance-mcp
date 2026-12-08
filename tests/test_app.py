from mcp.client import Client

import canada_vigilance_mcp


def test_package_has_version():
    assert canada_vigilance_mcp.__version__ is not None


async def test_mcp_server():
    async with Client(canada_vigilance_mcp.mcp) as client:
        result = await client.call_tool("greet", {"name": "test"})
        assert result.structured_content == {"result": "Hello, test!"}
