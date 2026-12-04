import os

from dotenv import load_dotenv
from langchain.mcp import MCPAdapter
from langchain_core.tools import BaseTool

from .observability_repository import ObservabilityRepository

load_dotenv()


class McpRepository:

    MCP_SERVER_URL = os.getenv("MCP_SERVER_URL")

    @staticmethod
    @ObservabilityRepository.trace
    async def load_tools(state: dict) -> list[BaseTool] | None:
        mcp_tools = None
        try:
            mcp_tools = await MCPAdapter(McpRepository.MCP_SERVER_URL).list_tools()
        except Exception as err:
            ObservabilityRepository.record_error(err)
        return mcp_tools
