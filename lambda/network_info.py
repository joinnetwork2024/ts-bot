"""Network-info Lambda tool for ts-bot (read-only).

Purpose: answer "what is the network state for this resource?" — the first
thing the troubleshooting agent needs before it can reason about a
connectivity symptom. The agent calls this through the AgentCore Gateway /
MCP; it never calls EC2 directly.

Interface
----------
Input event (JSON)::

    {"resource": {"vpc_id": "vpc-0123456789abcdef0"}, "region": "us-east-1"}

``resource`` holds exactly one of: ``vpc_id``, ``subnet_id``,
``security_group_id``, ``network_interface_id``, ``private_ip``.
``region`` is optional; it defaults to the ``AWS_REGION`` environment
variable, then ``us-east-1``.

Output (JSON)::

    {"ok": true, "resource": {...}}          on success
    {"ok": false, "error": {"code": ..., "message": ...}}   on failure

Read-only guarantee
-------------------
This module only ever calls EC2 ``describe_*`` APIs. It creates, modifies
and deletes nothing. The test suite asserts that every recorded call starts
with ``describe_``.

Testing without AWS
-------------------
``boto3`` is imported lazily inside :func:`_ec2_client` because it exists in
the Lambda runtime but not on the dev VM. Tests pass a fake client through
the ``_ec2`` parameter of :func:`lambda_handler`, so no AWS credentials or
network access are needed to run them::

    python3 -m unittest discover -s lambda/tests -v
"""

import ipaddress
import os
import re
import traceback

_ID_PATTERNS = {
    "vpc_id": re.compile(r"^vpc-[0-9a-f]{8,17}$"),
    "subnet_id": re.compile(r"^subnet-[0-9a-f]{8,17}$"),
    "security_group_id": re.compile(r"^sg-[0-9a-f]{8,17}$"),
    "network_interface_id": re.compile(r"^eni-[0-9a-f]{8,17}$"),
}
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d+$")


def _ec2_client(region):
    # Lazy import: boto3 is in the Lambda Python runtime, not on the dev VM.
    import boto3

    return boto3.client("ec2", region_name=region)


def _error(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}


def _strip(response):
    """Drop the ResponseMetadata wrapper AWS adds to every response."""
    if isinstance(response, dict):
        response = {k: v for k, v in response.items() if k != "ResponseMetadata"}
    return response


def _validate(event):
    """Return (kind, value, region) or raise ValueError."""
    if not isinstance(event, dict):
        raise ValueError("event must be a JSON object")
    resource = event.get("resource")
    if not isinstance(resource, dict) or not resource:
        raise ValueError("event.resource must be an object with exactly one identifier")
    if len(resource) != 1:
        raise ValueError("event.resource must hold exactly one identifier, got %d" % len(resource))
    kind, value = next(iter(resource.items()))
    if kind == "private_ip":
        try:
            ipaddress.ip_address(value)
        except ValueError:
            raise ValueError("private_ip %r is not a valid IP address" % (value,))
    elif kind in _ID_PATTERNS:
        if not isinstance(value, str) or not _ID_PATTERNS[kind].match(value):
            raise ValueError("%s %r is not a valid %s" % (kind, value, kind))
    else:
        raise ValueError(
            "unknown resource kind %r (want vpc_id, subnet_id, security_group_id, "
            "network_interface_id or private_ip)" % (kind,)
        )
    region = event.get("region") or os.environ.get("AWS_REGION") or "us-east-1"
    if not isinstance(region, str) or not _REGION_RE.match(region):
        raise ValueError("region %r is not a valid AWS region" % (region,))
    return kind, value, region


def _describe_vpc(ec2, vpc_id):
    out = {}
    out["vpc"] = _strip(ec2.describe_vpcs(VpcIds=[vpc_id])).get("Vpcs", [])
    out["route_tables"] = _strip(
        ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])
    ).get("RouteTables", [])
    out["security_groups"] = _strip(
        ec2.describe_security_groups(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])
    ).get("SecurityGroups", [])
    out["network_acls"] = _strip(
        ec2.describe_network_acls(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])
    ).get("NetworkAcls", [])
    return out


def _describe_subnet(ec2, subnet_id):
    out = {}
    out["subnet"] = _strip(ec2.describe_subnets(SubnetIds=[subnet_id])).get("Subnets", [])
    out["route_tables"] = _strip(
        ec2.describe_route_tables(
            Filters=[{"Name": "association.subnet-id", "Values": [subnet_id]}]
        )
    ).get("RouteTables", [])
    out["network_acls"] = _strip(
        ec2.describe_network_acls(
            Filters=[{"Name": "association.subnet-id", "Values": [subnet_id]}]
        )
    ).get("NetworkAcls", [])
    return out


def _describe_security_group(ec2, sg_id):
    return {
        "security_group": _strip(ec2.describe_security_groups(GroupIds=[sg_id])).get(
            "SecurityGroups", []
        )
    }


def _describe_eni(ec2, eni_id):
    return {
        "network_interface": _strip(
            ec2.describe_network_interfaces(NetworkInterfaceIds=[eni_id])
        ).get("NetworkInterfaces", [])
    }


def _describe_private_ip(ec2, private_ip):
    return {
        "network_interfaces": _strip(
            ec2.describe_network_interfaces(
                Filters=[{"Name": "private-ip-address", "Values": [private_ip]}]
            )
        ).get("NetworkInterfaces", [])
    }


_DESCRIBERS = {
    "vpc_id": _describe_vpc,
    "subnet_id": _describe_subnet,
    "security_group_id": _describe_security_group,
    "network_interface_id": _describe_eni,
    "private_ip": _describe_private_ip,
}


def lambda_handler(event, context=None, _ec2=None):
    """AWS Lambda entrypoint. ``_ec2`` is a test-only client override."""
    try:
        kind, value, region = _validate(event)
    except ValueError as exc:
        return _error("invalid_input", str(exc))
    try:
        ec2 = _ec2 if _ec2 is not None else _ec2_client(region)
        result = _DESCRIBERS[kind](ec2, value)
    except Exception as exc:  # noqa: BLE001 - Lambda must return a structured error, not raise
        traceback.print_exc()
        return _error("aws_error", "%s: %s" % (type(exc).__name__, exc))
    return {"ok": True, "resource": result}
