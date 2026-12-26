"""The visual check page builds from saved results, for both targets."""

import pytest

from src.measurement import regression
from src.visuals.report import build


@pytest.mark.parametrize("target", ["revenue", "transactions"])
def test_visual_check_page_builds(demo_copy, target):
    regression.fit(demo_copy, target)
    page = build(demo_copy, target).read_text(encoding="utf-8")
    assert "1. Weekly" in page and "3. Response curves" in page
    assert ("2b. Next-dollar ROI" in page) == (target == "revenue")      # ROI charts only for money targets


def test_revenue_split_shows_baseline_and_promotions_separately(demo_copy):
    regression.fit(demo_copy, "revenue")
    page = build(demo_copy, "revenue").read_text(encoding="utf-8")
    assert "Baseline (no ads, no sale)" in page and "Promotions" in page
