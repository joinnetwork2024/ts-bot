# ts-bot — AWS network troubleshooting agent

An AI troubleshooting agent on Amazon Bedrock AgentCore that helps engineers
diagnose AWS network problems: VPC routing, Transit Gateway, Direct Connect,
EKS networking, DNS, security groups / NACLs, and VPC Flow Logs.

## Status — scaffold, review round 1 applied

This is a plain Strands runtime (CodeZip, no Box) created from the AgentCore
CLI `agent-python-strands` template. What works now: the runtime boots, takes
a `prompt` or `messages`, keeps memory per session/actor, and streams replies.

What is NOT built yet: Gateway / MCP tools, Lambda tools (live network state,
Athena log queries), Knowledge Base, Guardrail. Those are the next steps.

## Architecture — routes, not permissions

```
user ──HTTPS──▶ AgentCore Runtime (Strands agent, main.py)
                    │  model: Bedrock global.anthropic.claude-sonnet-5-5
                    ├─▶ AgentCore Memory (semantic facts + episodic sessions)
                    ├─▶ Gateway / MCP ──▶ Lambdas (planned: network state, Athena logs)
                    └─▶ Knowledge Base on S3 Vectors (planned: runbooks, AWS docs)
```

Rules: shell is the only file tool; the corpus sits behind the Knowledge
Base / Gateway, never on attached storage; the vector DB is the retrieval
index, not the source of truth (the S3 documents are).

## Layout

- `app/agent/main.py` — entrypoint: validates the payload, builds the agent per session, streams events
- `app/agent/parse.py` — payload parsing + trailing-toolUse stripping
- `app/agent/model/load.py` — Bedrock model client
- `app/agent/memory/session.py` — AgentCore Memory session manager
- `app/agent/pyproject.toml` / `uv.lock` — dependencies (Strands, bedrock-agentcore)
- `agentcore/agentcore.json` — Runtime + Memory definition (CDK-managed)
- `tests/` — stdlib unittest suite (`python3 -m unittest discover -s tests -v`)

## Local dev / deploy / invoke

```bash
agentcore dev        # local server on 0.0.0.0:8080
agentcore deploy     # deploys the Runtime + Memory via CDK
agentcore invoke --runtime agent --payload '{"prompt":"Hello!"}'
```

Payload: `{"prompt": "..."}` or `{"messages": [...]}` plus optional
`actorId`. The session id comes from the
`X-Amzn-Bedrock-AgentCore-Runtime-Session-Id` header; without it, each
invocation gets a fresh session (no shared default session).

## Review log

- Round 1 (2026-12-09): removed the template `add_numbers` demo tool;
  troubleshooting system prompt; empty-payload guard (empty prompt /
  empty messages rejected at the boundary); invalid payloads return an
  error chunk instead of a stack trace; no shared default session.
  Open: HTTP status mapping for invalid payloads is unverified (the error
  surfaces as a stream chunk); memory `relevance_score=0.0` means no
  score filtering — needs a threshold test before production.
