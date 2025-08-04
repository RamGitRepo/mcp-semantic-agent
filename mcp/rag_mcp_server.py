from mcp.server.fastmcp import FastMCP
from fastapi import Request
import httpx, os, sys
import uvicorn
from dotenv import load_dotenv
load_dotenv()

mcp = FastMCP(name="get_skills")

# Register tool
@mcp.tool(name="get_skills")
async def get_skills(user_input: str, conversation_id: str) -> str:
    try:
        print(f"get FastMCP get_skills: {user_input}")
        azure_func_url = os.getenv("AZURE_FUNC_URL")
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                azure_func_url,
                json={"Question": user_input, "conversation_id": conversation_id}
            )
        response.raise_for_status()
        
        data = response.json()
        answer = data.get("answer", "").strip()
        
        print(f"FastMCP Output: {response.json()}")
        if not answer or "not available" in answer.lower() or "no answer" in answer.lower():
           return "[NO_CV_SKILLS_FOUND]"
        return answer
    
    except Exception as e:
        return f"[RAG Tool Error] {e}"

# Run server
if __name__ == "__main__":
    try:
        print("🎯 MCP Stdio started", file=sys.stderr, flush=True)
        mcp.run(transport='stdio')
    except Exception as e:
        print(f"❌ MCP crashed on startup: {e}", flush=True)
