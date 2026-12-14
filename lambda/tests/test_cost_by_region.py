import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cost_by_region import get_cost_by_region


class FakeCE:
    def __init__(self):
        self.calls = []

    def get_cost_and_usage(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "ResultsByTime": [
                {
                    "Groups": [
                        {
                            "Keys": ["us-east-1"],
                            "Metrics": {
                                "UnblendedCost": {"Amount": "12.345", "Unit": "USD"}
                            },
                        },
                        {
                            "Keys": ["eu-west-2"],
                            "Metrics": {
                                "UnblendedCost": {"Amount": "3.10", "Unit": "USD"}
                            },
                        },
                        {
                            "Keys": ["NoRegion"],
                            "Metrics": {
                                "UnblendedCost": {"Amount": "0.50", "Unit": "USD"}
                            },
                        },
                    ]
                }
            ]
        }


def test_ranks_regions_and_totals():
    result = get_cost_by_region({}, ce_client=FakeCE(), today=date(2026, 12, 14))
    assert result["most_expensive_region"] == "us-east-1"
    assert result["total"] == 15.95
    assert result["by_region"][0] == {"region": "us-east-1", "cost": 12.35}
    assert result["period"] == {"start": "2026-12-01", "end_exclusive": "2026-12-15"}


def test_only_read_only_call_with_region_grouping():
    fake = FakeCE()
    get_cost_by_region({}, ce_client=fake, today=date(2026, 12, 14))
    assert len(fake.calls) == 1
    assert fake.calls[0]["GroupBy"] == [{"Type": "DIMENSION", "Key": "REGION"}]
    assert fake.calls[0]["Metrics"] == ["UnblendedCost"]


def test_custom_window_and_nested_arguments():
    fake = FakeCE()
    result = get_cost_by_region(
        {"arguments": {"start": "2026-11-01", "end": "2026-12-01"}},
        ce_client=fake,
        today=date(2026, 12, 14),
    )
    assert result["period"] == {"start": "2026-11-01", "end_exclusive": "2026-12-01"}


def test_error_is_surfaced_not_invented():
    class BrokenCE:
        def get_cost_and_usage(self, **kwargs):
            raise RuntimeError("AccessDenied")

    result = get_cost_by_region({}, ce_client=BrokenCE(), today=date(2026, 12, 14))
    assert "AccessDenied" in result["error"]
    assert "total" not in result
