# ts-bot — AWS network troubleshooting agent

An AI troubleshooting agent on Amazon Bedrock AgentCore that helps engineers
diagnose AWS network problems: VPC routing, Transit Gateway, Direct Connect,
EKS networking, DNS, security groups / NACLs, and VPC Flow Logs.

## Status — scaffold, review round 1 applied, tools batch 1

This is a plain Strands runtime (CodeZip, no Box) created from the AgentCore
CLI `agent-python-strands` template. What works now: the runtime boots, takes
a `prompt` or `messages`, keeps memory per session/actor, and streams replies.

Model: Claude Haiku 4.5 (`global.anthropic.claude-haiku-4-5-20251001-v1:0`,
lab default — cheapest Anthropic tier, still strong on agentic tool use).
Override with `TSBOT_MODEL_ID`, e.g. `global.anthropic.claude-sonnet-5-5`.

What is NOT built yet: the Athena log tool, Knowledge Base, Guardrail.
The first Lambda tool (network-info) is written and tested; the Gateway /
MCP wiring exists but is unverified — see below.

## Architecture — routes, not permissions

```
user ──HTTPS──▶ AgentCore Runtime (Strands agent, main.py)
                    │  model: Bedrock global.anthropic.claude-haiku-4-5-20251001-v1:0 (lab default)
                    ├─▶ AgentCore Memory (semantic facts + episodic sessions)
                    ├─▶ Gateway / MCP ──▶ Lambdas: network-info (built, tested);
                    │                      Athena Flow Logs (next)
                    └─▶ Knowledge Base on S3 Vectors (planned: runbooks, AWS docs)
```

Rules: shell is the only file tool; the corpus sits behind the Knowledge
Base / Gateway, never on attached storage; the vector DB is the retrieval
index, not the source of truth (the S3 documents are).

## Layout

- `app/agent/main.py` — entrypoint: validates the payload, builds the agent per session, streams events
- `app/agent/parse.py` — payload parsing + trailing-toolUse stripping
- `app/agent/model/load.py` — Bedrock model client (Haiku 4.5 lab default, `TSBOT_MODEL_ID` override)
- `app/agent/gateway.py` — Gateway / MCP wiring (returns [] when `TSBOT_GATEWAY_MCP_URL` is unset)
- `app/agent/memory/session.py` — AgentCore Memory session manager
- `app/agent/pyproject.toml` / `uv.lock` — dependencies (Strands, bedrock-agentcore)
- `agentcore/agentcore.json` — Runtime + Memory definition (CDK-managed)
- `lambda/network_info.py` — read-only EC2 describe tool (VPC / subnet / SG / ENI / private IP)
- `lambda/tests/` — tests for the Lambda tools (`python3 -m unittest discover -s lambda/tests -v`)
- `tests/` — stdlib unittest suite (`python3 -m unittest discover -s tests -v`)

## Tools — how they deploy (Gateway / MCP → Lambda)

1. Deploy the Lambda: `lambda/network_info.py` is a plain handler
   (`lambda_handler(event, context)`). It needs an IAM role with read-only
   EC2 describe permissions (`ec2:DescribeVpcs`, `DescribeSubnets`,
   `DescribeRouteTables`, `DescribeSecurityGroups`, `DescribeNetworkAcls`,
   `DescribeNetworkInterfaces`) and nothing else — no write permissions.
2. Expose it through the AgentCore Gateway as an MCP server / Lambda target
   (CLI on the deploy machine; the Gateway URL goes to the runtime as
   `TSBOT_GATEWAY_MCP_URL`).
3. The agent picks the tools up at startup through `app/agent/gateway.py`.
   Without the env var it runs with no tools, as before.

If the Lambda cannot access something, paste the exact error: the handler
returns `{"ok": false, "error": {"code": "aws_error", ...}}` — do not
diagnose it as IAM / VPC / data without the error text.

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

- Round 2 batch 1 (2026-12-10): model switched to Claude Haiku 4.5
  (`global.anthropic.claude-haiku-4-5-20251001-v1:0`, lab default — cheapest
  Anthropic tier) with a `TSBOT_MODEL_ID` env override; network-info Lambda
  tool written (read-only EC2 describes, 14 tests passing); Gateway / MCP
  wiring added (`app/agent/gateway.py`, active only when
  `TSBOT_GATEWAY_MCP_URL` is set). Unverified: the Gateway wiring has never
  been imported or run (no strands/boto3 on the dev VM) — verify with
  `agentcore dev` once the Gateway is deployed. Next: Athena Flow Logs
  Lambda tool, then the Knowledge Base corpus.
- Round 1 (2026-12-09): removed the template `add_numbers` demo tool;
  troubleshooting system prompt; empty-payload guard (empty prompt /
  empty messages rejected at the boundary); invalid payloads return an
  error chunk instead of a stack trace; no shared default session.
  Open: HTTP status mapping for invalid payloads is unverified (the error
  surfaces as a stream chunk); memory `relevance_score=0.0` means no
  score filtering — needs a threshold test before production.
