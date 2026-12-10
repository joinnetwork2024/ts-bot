import os

from strands.models.bedrock import BedrockModel

# Lab default: Claude Haiku 4.5 — Anthropic's cheapest tier, still strong on
# agentic tool use (AWS: "optimized for speed and efficiency with strong
# coding and agent performance"). Global inference profile ID, verified
# against the AWS model card (docs.aws.amazon.com/bedrock, Claude Haiku 4.5):
# bedrock-runtime needs a geo/global inference profile ID, the bare model ID
# is not supported for on-demand throughput.
# Override with TSBOT_MODEL_ID, e.g. global.anthropic.claude-sonnet-5-5.
DEFAULT_MODEL_ID = "global.anthropic.claude-haiku-4-5-20251001-v1:0"


def resolve_model_id() -> str:
    """Model ID the agent runs on: env override, else the lab default."""
    return os.environ.get("TSBOT_MODEL_ID") or DEFAULT_MODEL_ID


def load_model() -> BedrockModel:
    """Get Bedrock model client using IAM credentials."""
    return BedrockModel(model_id=resolve_model_id())
