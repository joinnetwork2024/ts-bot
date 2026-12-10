"""Bedrock Knowledge Base retrieval tool for ts-bot.

Direct Retrieve tool (no Lambda, no Gateway): the agent calls the Bedrock
Knowledge Base holding the troubleshooting corpus and gets back the
matching chunks. This is the fastest route to KB retrieval while Lambda is
restricted (AWS security case, Dec 2026) — a Gateway Lambda tool for the
same KB can replace it later, and the agent code will not need to change
for that; only the tool source changes.

KB: the id comes from the TSBOT_KB_ID environment variable only — it is
never hard-coded in this repo, so the public repo carries no KB id. The KB
was created 10 Dec 2026 with Titan Text Embeddings V2 (confirm on the KB
details page). The KB is EMPTY until a data source is attached and synced;
until then retrieve returns zero results, which is correct behaviour, not
an error.

The runtime's IAM role needs bedrock:Retrieve on this KB. If the agent
reports it cannot query the KB, that permission is the first thing to
check.
"""

import os

DEFAULT_REGION = "us-east-1"


def resolve_kb_id():
    """KB id from TSBOT_KB_ID only. Returns None when unset — the KB id is
    never hard-coded in this repo."""
    return os.environ.get("TSBOT_KB_ID", "").strip() or None


def resolve_kb_region():
    """Region of the KB: TSBOT_KB_REGION wins, then AWS_REGION, else us-east-1."""
    return (
        os.environ.get("TSBOT_KB_REGION", "").strip()
        or os.environ.get("AWS_REGION", "").strip()
        or DEFAULT_REGION
    )


def retrieve_from_kb(query, top_k=5, client=None, kb_id=None, region=None):
    """Retrieve troubleshooting chunks from the KB.

    Returns a list of dicts: {"text": str, "source": str, "score": float}.
    Empty list when nothing matches. `client` is injectable so tests can
    pass a fake without boto3. Raises ValueError when no KB id is
    configured (TSBOT_KB_ID unset and no kb_id passed). On failure the
    client's own error is raised; the @tool wrapper below turns it into a
    readable message for the model instead of crashing the agent.
    """
    kb_id = kb_id or resolve_kb_id()
    if not kb_id:
        raise ValueError(
            "TSBOT_KB_ID is not set — set it to the Bedrock Knowledge Base "
            "id in the runtime environment."
        )
    region = region or resolve_kb_region()
    if client is None:
        import boto3

        client = boto3.client("bedrock-agent-runtime", region_name=region)
    response = client.retrieve(
        knowledgeBaseId=kb_id,
        retrievalQuery={"text": query},
        retrievalConfiguration={
            "vectorSearchConfiguration": {"numberOfResults": top_k}
        },
    )
    chunks = []
    for result in response.get("retrievalResults", []):
        chunks.append(
            {
                "text": result.get("content", {}).get("text", ""),
                "source": result.get("location", {}).get("s3Location", {}).get(
                    "uri", ""
                ),
                "score": result.get("score", 0.0),
            }
        )
    return chunks


def format_chunks(chunks):
    """Render retrieved chunks as plain text for the model."""
    if not chunks:
        return "No matching troubleshooting records found in the knowledge base."
    lines = []
    for i, chunk in enumerate(chunks, 1):
        lines.append(
            f"[{i}] (score {chunk['score']:.2f}, "
            f"source: {chunk['source'] or 'unknown'})\n{chunk['text']}"
        )
    return "\n\n".join(lines)


def get_kb_tools():
    """Strands tools for KB retrieval. Returns [] when TSBOT_KB_ID is not
    set, so the agent still runs without KB retrieval — same pattern as
    the Gateway tools. The strands import is lazy so this module can be
    imported (and its retrieval logic tested) without the agent runtime
    installed."""
    if not resolve_kb_id():
        return []
    from strands import tool

    @tool
    def search_troubleshooting_kb(query: str, top_k: int = 5) -> str:
        """Search the troubleshooting knowledge base for past incident
        records, runbooks, and network troubleshooting guidance. Use this
        BEFORE diagnosing, when the question matches a past incident or a
        known procedure. Returns the matching records with their source;
        if nothing matches, say so instead of guessing.
        """
        try:
            chunks = retrieve_from_kb(query, top_k=top_k)
        except Exception as exc:  # noqa: BLE001 - surface as text, not a crash
            return f"Knowledge base query failed: {exc}"
        return format_chunks(chunks)

    return [search_troubleshooting_kb]
