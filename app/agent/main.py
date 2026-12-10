import uuid
from functools import lru_cache

from strands import Agent
from strands.agent.conversation_manager.null_conversation_manager import NullConversationManager
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from model.load import load_model
from parse import parse_payload
from memory.session import get_memory_session_manager

DEFAULT_SYSTEM_PROMPT = (
    "You are ts-bot, an AWS network troubleshooting assistant. "
    "You help engineers diagnose connectivity and network problems in AWS: "
    "VPC routing, Transit Gateway, Direct Connect, EKS networking, DNS, "
    "security groups and NACLs, and VPC Flow Logs. "
    "Ask for the specific resource, region, and time window before diagnosing. "
    "Ground every conclusion in tool output or retrieved documentation; "
    "never invent configuration, IDs, or log entries. "
    "Use search_troubleshooting_kb to look up past incident records and "
    "runbooks before diagnosing; if it returns nothing, say so and "
    "diagnose from tool output only. "
    "If the evidence is missing or inconclusive, say so and name the exact check that would settle it. "
    "Answer concisely: symptom, most likely cause, the check to run, and the fix."
)

# Tools: the KB retrieval tool is always on (direct Bedrock Retrieve, no
# Lambda/Gateway needed); Gateway / MCP tools join it when the Gateway is
# deployed. get_gateway_tools() returns [] when TSBOT_GATEWAY_MCP_URL is
# unset, so the agent still runs until the Gateway is deployed. See
# kb.py and gateway.py.
from gateway import get_gateway_tools
from kb import get_kb_tools

tools = get_kb_tools() + get_gateway_tools()

def _make_conversation_manager():
    return NullConversationManager()

@lru_cache(maxsize=128)
def _get_agent(session_id: str, actor_id: str) -> Agent:
    """Given a session_id and actor_id, return or construct the corresponding Strands agent.
    Note: caching helps avoid repeated identity fetches on non-bedrock model loads
    and supports in-memory session management for local dev."""
    return Agent(
        model=load_model(),
        session_manager=get_memory_session_manager(session_id, actor_id),
        conversation_manager=_make_conversation_manager(),
        system_prompt=DEFAULT_SYSTEM_PROMPT,
        tools=tools,
    )

def create_app():
    app = BedrockAgentCoreApp()
    log = app.logger

    @app.entrypoint
    async def invoke(payload, context):
        log.info("Invoking Agent.....")

        try:
            prompt, actor_id = parse_payload(payload)
        except ValueError as exc:
            # Fail fast at the boundary: never send an empty or malformed
            # prompt to the model, and never leak a stack trace to the caller.
            # NOTE: this surfaces as an error chunk in the stream, not a
            # verified HTTP 400 — the SDK's HTTP mapping is untested.
            log.warning(f"Rejected invalid payload: {exc}")
            yield {"error": {"code": "invalid_payload", "message": str(exc)}}
            return

        session_id = getattr(context, "session_id", None)
        if not session_id:
            # No session header: mint a fresh id. Sharing one default
            # session would mix different callers' memory namespaces.
            session_id = uuid.uuid4().hex
            log.info(f"No session header, minted session_id={session_id}")

        log.info(f"Invoking with session_id={session_id} and actor_id={actor_id}")
        agent = _get_agent(session_id, actor_id)

        async for event in agent.stream_async(prompt):
            if not isinstance(event, dict) or "event" not in event:
                continue
            cbs = event["event"].get("contentBlockStart")
            if cbs is not None and not cbs.get("start"):
                continue
            yield event

    return app

app = create_app()
if __name__ == "__main__":
    app.run()
