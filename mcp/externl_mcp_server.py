from mcp.server.fastmcp import FastMCP
from fastapi import Request
import httpx, os
import uvicorn
from dotenv import load_dotenv
load_dotenv()

# Initialize MCP app
mcp = FastMCP(name="websearch_resources", host="0.0.0.0", port=8080)

# Set API key from env or hardcoded fallback
TAVILY_API_KEY = os.getenv("tvly_api_key")
TAVILY_ENDPOINT = "https://api.tavily.com/search"

# Register tool
@mcp.tool(name="websearch_resources")
async def websearch_resources(refined_query: str, skill_summary: str) -> str:
    try:
        # Combine refined query with skill summary to give Tavily more context
        combined_query = (
            f"{refined_query.strip()}.\n\n"
            f"The user currently has the following skills:\n{skill_summary.strip()}\n\n"
            "What skills or knowledge are missing or should be added?"
        )
        print(f"FastMCP Tavily search: {combined_query}")
        headers = {"Content-Type": "application/json"}
        payload = {
            "api_key": TAVILY_API_KEY,
            "query": refined_query,
            "search_depth": "advanced",
            "include_answer": True,
            "include_images": False
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                TAVILY_ENDPOINT, headers=headers, json=payload, timeout=20.0
            )

        response.raise_for_status()
        data = response.json()

        answer = data.get("answer", "No answer found.")
        sources = "\n".join([item.get("url", "") for item in data.get("results", [])[:5]])

        result = f"{answer}\n\nTop Sources:\n{sources}"
        print(f"FastMCP Output: {result}")
        return result

    except Exception as e:
        return f"[Tavily Plugin Error] {str(e)}"


# Run server
if __name__ == "__main__":
    mcp.run(transport="sse")
