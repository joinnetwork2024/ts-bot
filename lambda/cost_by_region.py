"""Cost-by-region tool for the AgentCore Gateway (MCP target).

Answers one question: month-to-date AWS spend, broken down by region,
and which region costs the most. Read-only: the only AWS call is
Cost Explorer GetCostAndUsage. Note each Cost Explorer API request
itself costs USD 0.01, so this tool is for occasional checks, not
polling.

Gateway tool contract: the Gateway invokes this Lambda with the tool
arguments as the event. An optional "start" / "end" (YYYY-MM-DD) may
override the default month-to-date window.
"""

from datetime import date, timedelta

try:
    import boto3
except ImportError:  # tests inject a fake client; boto3 exists in Lambda
    boto3 = None


def _default_window(today=None):
    today = today or date.today()
    start = today.replace(day=1)
    # Cost Explorer end date is exclusive; use tomorrow to include today.
    end = today + timedelta(days=1)
    return start.isoformat(), end.isoformat()


def _parse_event(event):
    if not isinstance(event, dict):
        return {}
    # Gateway may nest arguments under "arguments" depending on target type.
    args = event.get("arguments")
    return args if isinstance(args, dict) else event


def get_cost_by_region(event=None, ce_client=None, today=None):
    args = _parse_event(event or {})
    start, end = _default_window(today)
    start = args.get("start") or start
    end = args.get("end") or end

    if ce_client is None:
        if boto3 is None:
            return {"error": "boto3 is not available in this environment"}
        # Cost Explorer is a global service with its endpoint in us-east-1.
        ce_client = boto3.client("ce", region_name="us-east-1")

    try:
        response = ce_client.get_cost_and_usage(
            TimePeriod={"Start": start, "End": end},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            GroupBy=[{"Type": "DIMENSION", "Key": "REGION"}],
        )
    except Exception as exc:  # surface the AWS error, never invent numbers
        return {"error": f"Cost Explorer query failed: {exc}"}

    by_region = {}
    unit = "USD"
    for period in response.get("ResultsByTime", []):
        for group in period.get("Groups", []):
            region = group["Keys"][0] if group.get("Keys") else "unknown"
            amount = group.get("Metrics", {}).get("UnblendedCost", {})
            unit = amount.get("Unit", unit)
            by_region[region] = by_region.get(region, 0.0) + float(
                amount.get("Amount", 0.0)
            )

    ranked = sorted(by_region.items(), key=lambda item: item[1], reverse=True)
    total = sum(by_region.values())
    return {
        "period": {"start": start, "end_exclusive": end},
        "currency": unit,
        "total": round(total, 2),
        "by_region": [
            {"region": region, "cost": round(cost, 2)} for region, cost in ranked
        ],
        "most_expensive_region": ranked[0][0] if ranked else None,
        "note": "Unblended cost. Each Cost Explorer API request costs USD 0.01.",
    }


def lambda_handler(event, context=None):
    return get_cost_by_region(event)
