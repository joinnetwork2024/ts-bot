"""Tests for lambda/network_info.py — no AWS credentials or network needed.

The handler takes a fake EC2 client through its ``_ec2`` parameter, so
every test runs against canned responses. Run from the repo root:

    python3 -m unittest discover -s lambda/tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import network_info


class FakeEC2:
    """Stand-in for a boto3 EC2 client: canned responses, records calls."""

    def __init__(self, responses=None, fail_with=None):
        self.responses = responses or {}
        self.fail_with = fail_with
        self.calls = []

    def __getattr__(self, name):
        def _call(**kwargs):
            self.calls.append((name, kwargs))
            if self.fail_with is not None:
                raise self.fail_with
            return dict(self.responses.get(name, {}))

        return _call


def _vpc_event(vpc_id="vpc-0123456789abcdef0", region="us-east-1"):
    return {"resource": {"vpc_id": vpc_id}, "region": region}


class TestNetworkInfo(unittest.TestCase):
    def test_vpc_lookup_returns_vpc_routes_sgs_and_nacls(self):
        fake = FakeEC2(
            {
                "describe_vpcs": {"Vpcs": [{"VpcId": "vpc-0123456789abcdef0"}]},
                "describe_route_tables": {"RouteTables": [{"RouteTableId": "rtb-1"}]},
                "describe_security_groups": {"SecurityGroups": [{"GroupId": "sg-1"}]},
                "describe_network_acls": {"NetworkAcls": [{"NetworkAclId": "acl-1"}]},
            }
        )
        out = network_info.lambda_handler(_vpc_event(), _ec2=fake)
        self.assertTrue(out["ok"])
        self.assertEqual(out["resource"]["vpc"][0]["VpcId"], "vpc-0123456789abcdef0")
        self.assertEqual(len(out["resource"]["route_tables"]), 1)
        self.assertEqual(len(out["resource"]["security_groups"]), 1)
        self.assertEqual(len(out["resource"]["network_acls"]), 1)

    def test_only_describe_calls_are_made(self):
        fake = FakeEC2(
            {
                "describe_vpcs": {"Vpcs": []},
                "describe_route_tables": {"RouteTables": []},
                "describe_security_groups": {"SecurityGroups": []},
                "describe_network_acls": {"NetworkAcls": []},
            }
        )
        network_info.lambda_handler(_vpc_event(), _ec2=fake)
        self.assertTrue(fake.calls)
        for name, _kwargs in fake.calls:
            self.assertTrue(
                name.startswith("describe_"), "non-read call made: %s" % name
            )

    def test_security_group_lookup(self):
        fake = FakeEC2(
            {"describe_security_groups": {"SecurityGroups": [{"GroupId": "sg-0123456789abcdef0"}]}}
        )
        out = network_info.lambda_handler(
            {"resource": {"security_group_id": "sg-0123456789abcdef0"}, "region": "eu-west-2"},
            _ec2=fake,
        )
        self.assertTrue(out["ok"])
        self.assertEqual(
            out["resource"]["security_group"][0]["GroupId"], "sg-0123456789abcdef0"
        )
        self.assertEqual(fake.calls[0][0], "describe_security_groups")
        self.assertEqual(fake.calls[0][1], {"GroupIds": ["sg-0123456789abcdef0"]})

    def test_subnet_lookup_includes_route_table_and_nacl(self):
        fake = FakeEC2(
            {
                "describe_subnets": {"Subnets": [{"SubnetId": "subnet-0123456789abcdef0"}]},
                "describe_route_tables": {"RouteTables": [{"RouteTableId": "rtb-2"}]},
                "describe_network_acls": {"NetworkAcls": [{"NetworkAclId": "acl-2"}]},
            }
        )
        out = network_info.lambda_handler(
            {"resource": {"subnet_id": "subnet-0123456789abcdef0"}}, _ec2=fake
        )
        self.assertTrue(out["ok"])
        self.assertEqual(out["resource"]["subnet"][0]["SubnetId"], "subnet-0123456789abcdef0")
        self.assertEqual(len(out["resource"]["route_tables"]), 1)
        self.assertEqual(len(out["resource"]["network_acls"]), 1)

    def test_private_ip_lookup_filters_by_ip(self):
        fake = FakeEC2({"describe_network_interfaces": {"NetworkInterfaces": [{"NetworkInterfaceId": "eni-1"}]}})
        out = network_info.lambda_handler(
            {"resource": {"private_ip": "10.0.1.5"}}, _ec2=fake
        )
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["resource"]["network_interfaces"]), 1)
        self.assertEqual(
            fake.calls[0][1],
            {"Filters": [{"Name": "private-ip-address", "Values": ["10.0.1.5"]}]},
        )

    def test_eni_lookup(self):
        fake = FakeEC2({"describe_network_interfaces": {"NetworkInterfaces": [{"NetworkInterfaceId": "eni-0123456789abcdef0"}]}})
        out = network_info.lambda_handler(
            {"resource": {"network_interface_id": "eni-0123456789abcdef0"}}, _ec2=fake
        )
        self.assertTrue(out["ok"])
        self.assertEqual(
            out["resource"]["network_interface"][0]["NetworkInterfaceId"],
            "eni-0123456789abcdef0",
        )

    def test_invalid_vpc_id_rejected_without_aws_call(self):
        fake = FakeEC2()
        out = network_info.lambda_handler({"resource": {"vpc_id": "vpc-xyz"}}, _ec2=fake)
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_input")
        self.assertEqual(fake.calls, [])

    def test_invalid_ip_rejected(self):
        fake = FakeEC2()
        out = network_info.lambda_handler({"resource": {"private_ip": "999.1.1.1"}}, _ec2=fake)
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_input")
        self.assertEqual(fake.calls, [])

    def test_two_identifiers_rejected(self):
        fake = FakeEC2()
        out = network_info.lambda_handler(
            {"resource": {"vpc_id": "vpc-0123456789abcdef0", "subnet_id": "subnet-0123456789abcdef0"}},
            _ec2=fake,
        )
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_input")
        self.assertEqual(fake.calls, [])

    def test_missing_resource_rejected(self):
        fake = FakeEC2()
        out = network_info.lambda_handler({}, _ec2=fake)
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_input")

    def test_unknown_kind_rejected(self):
        fake = FakeEC2()
        out = network_info.lambda_handler({"resource": {"instance_id": "i-0123456789abcdef0"}}, _ec2=fake)
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_input")

    def test_bad_region_rejected(self):
        fake = FakeEC2()
        out = network_info.lambda_handler(
            {"resource": {"vpc_id": "vpc-0123456789abcdef0"}, "region": "nowhere-1"},
            _ec2=fake,
        )
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_input")
        self.assertEqual(fake.calls, [])

    def test_aws_error_returns_structured_error(self):
        fake = FakeEC2(fail_with=RuntimeError("AccessDenied"))
        out = network_info.lambda_handler(_vpc_event(), _ec2=fake)
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "aws_error")
        self.assertIn("AccessDenied", out["error"]["message"])

    def test_response_metadata_stripped(self):
        fake = FakeEC2(
            {
                "describe_vpcs": {
                    "Vpcs": [{"VpcId": "vpc-0123456789abcdef0"}],
                    "ResponseMetadata": {"RequestId": "abc"},
                },
                "describe_route_tables": {"RouteTables": []},
                "describe_security_groups": {"SecurityGroups": []},
                "describe_network_acls": {"NetworkAcls": []},
            }
        )
        out = network_info.lambda_handler(_vpc_event(), _ec2=fake)
        self.assertNotIn("ResponseMetadata", out["resource"])


if __name__ == "__main__":
    unittest.main()
