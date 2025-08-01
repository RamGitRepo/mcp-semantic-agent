from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
import httpx
import sys
import os
import uvicorn
from fastapi.responses import JSONResponse
import asyncio
from semantic_kernel.connectors.mcp import MCPSsePlugin, MCPStdioPlugin
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from semantic_kernel.agents import ChatCompletionAgent
from semantic_kernel.functions import kernel_function
from semantic_kernel.connectors.ai.open_ai import AzureChatCompletion
from openai import AzureOpenAI
from client import clientagt_cache
from semantic_kernel import Kernel
from dotenv import load_dotenv
load_dotenv()


tvly_api_key = os.getenv("tvly_api_key")
api_version = os.getenv("api_version")
AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_KEY")
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_MODEL = "gpt-35-turbo"



# ------------------ Azure Kernel ------------------
def get_azure_kernel():
    kernel = Kernel()
    kernel.add_service(
        AzureChatCompletion(
            deployment_name=AZURE_OPENAI_MODEL,
            api_key=AZURE_OPENAI_KEY,
            endpoint=AZURE_OPENAI_ENDPOINT,
            service_id="azure-chat"
        )
    )
    return kernel


# ------------------ Refiner Plugin ------------------
class QueryRefinerPlugin:
    def __init__(self):
        self.client = AzureOpenAI(
            api_key=os.getenv("AZURE_OPENAI_KEY"),
            api_version=os.getenv("api_version"),
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT")
        )
        self.model = "gpt-35-turbo"  # Use your deployed model name

    @kernel_function(name="refine_query", description="Cleans and reframes user input using LLM")
    async def refine_query(self, query: str) -> str:
        try:
            prompt = f"""
            You are a smart assistant that refines casual or vague user queries into clear, structured intent statements.
            Rephrase the input for clarity and remove filler words.

            Original Query: "{query.strip()}"
            Refined Intent:"""

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are a query refiner that restructures raw user questions into clean, intent-focused queries."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.2,
                max_tokens=60
            )

            refined_query = response.choices[0].message.content.strip()
            print(f"\n[QueryRefinerPlugin] Refined: {refined_query}")
            return refined_query

        except Exception as e:
            fallback = f"Refined intent from user: {query.strip().capitalize()}."
            print(f"[QueryRefinerPlugin] ⚠️ Fallback due to error: {e}")
            return fallback
        

# ------------------ MCP Plugin (Stdio CV    skill) ------------------
async def cvSkillsPlugin():
    print("🔄 cvSkillsPlugin...")
    # Use correct relative path to reach sibling "mcp" folder
    script_path = os.path.join(os.path.dirname(__file__), "..", "mcp", "rag_mcp_server.py")
    script_path = os.path.abspath(script_path)  # make it absolute
    skillplugin = MCPStdioPlugin(
        name="get_skills",
        description="Fetch CV skills using RAG",
        command="python",
        args=[script_path]
    )
    await skillplugin.connect()
    await skillplugin.load_tools()
    return skillplugin


# ------------------ MCP Plugin (External API skill) ------------------
async def externalMcpPlugin():
    print("🔄 externalMcpPlugin...")
    websearchplugin = MCPSsePlugin(
        name="websearch_resources",
        description="Fetch to compare the user's current skill and suggest additional skills required or any skills lacks",
        url=""
    )
    await websearchplugin.connect()
    await websearchplugin.load_tools()
    return websearchplugin


# ------------------ Run Agent ------------------
async def run_sk_agent(user_input, conversation_id):
    answer_cache_key = f"answer:{conversation_id}:{user_input}"
    cached_answer = clientagt_cache.get(answer_cache_key)
    if cached_answer:
        return cached_answer
    
    kernel = get_azure_kernel()

    refine_plugin = QueryRefinerPlugin()
    cv_skills_plugin = await cvSkillsPlugin()
    external_mcp_plugin = await externalMcpPlugin()
    if external_mcp_plugin is None:
        raise ValueError("websearch_resources plugin failed to load")

    agent = ChatCompletionAgent(
        service=kernel.get_service("azure-chat"),
        name="azure-agent",
        instructions=(
            "You are a concise and structured career assistant.\n"
            "Step 1: Call refine_query(user_input) to clean and normalize the user's query.\n"
            "Step 2: Call get_skills(refined_query, conversation_id) to retrieve the user's current skill summary from their CV, If 'The answer is not available in the provided context': say 'suggested improvement for user query'"".\n"
            "Step 3: Call websearch_resources(refined_query) to compare market-required skills and then lists the suggested improvements and resources based on skills not by user name.\n"
            "Step 4: Generate the optimal response from this refined_query which retrieved message from 'get_skills' and 'websearch_resources'.\n\n"
            "Do not change or paraphrase the CV summary. Do not include user names or roles unless explicitly mentioned in the output. Do not add any introductions like 'Based on the CV'."
        ),
        plugins=[refine_plugin, cv_skills_plugin, external_mcp_plugin]
    )

    combined_input = f"[user_input:{user_input}]\n\n[conversation_id:{conversation_id}]"
    response = await agent.get_response(combined_input)
    agent_response = str(response.content).strip()

    clientagt_cache.append(conversation_id, "user", user_input)
    clientagt_cache.append(conversation_id, "assistant", agent_response)
    clientagt_cache.set(answer_cache_key, agent_response)

    return agent_response

# ------------------ FastAPI App ------------------
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    Question: str
    conversation_id: str = None

@app.post("/api/agtchat")
async def chat(req: ChatRequest):
    answer = await run_sk_agent(req.Question, req.conversation_id)
    return JSONResponse(content={"answer": answer})

if __name__ == "__main__":
    uvicorn.run("client_agent:app", host="0.0.0.0", port=7081, reload=True)
