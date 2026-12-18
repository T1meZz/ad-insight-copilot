"""Expected-document cases for knowledge-base retrieval (written by the KB author: optimistic)."""

CATEGORY_TO_PLAYBOOK = {
    "landing_page": "play_landing_page_mobile.md", "creative_refresh": "play_creative_fatigue.md",
    "budget_pacing": "play_budget_pacing.md", "tracking": "play_tracking_qa.md", "bidding": "play_auction_cpm_inflation.md",
}
CATEGORY_TO_CASE = {
    "landing_page": "case_mobile_checkout_regression.md", "creative_refresh": "case_video_creative_fatigue.md",
    "budget_pacing": "case_budget_cap_overspend.md", "tracking": "case_tracking_outage_migration.md",
    "bidding": "case_seasonal_cpm_surge.md",
}

QUESTIONS = [
    ("Why is CTR on my video campaign falling week after week while CPM stays flat?", "play_creative_fatigue.md"),
    ("Our ads have run with the same creative for six weeks and fewer people click", "play_creative_fatigue.md"),
    ("Conversion rate dropped only on phones after the website release", "play_landing_page_mobile.md"),
    ("Clicks are steady but checkout completions fell on mobile", "play_landing_page_mobile.md"),
    ("We suddenly recorded zero conversions for three days but clicks continued", "play_tracking_qa.md"),
    ("Did our conversion tag break after the site migration?", "play_tracking_qa.md"),
    ("Daily spend jumped to more than twice the normal budget", "play_budget_pacing.md"),
    ("How do I stop a campaign from overspending its budget?", "play_budget_pacing.md"),
    ("CPM went up during the holiday season and our CPA rose", "play_auction_cpm_inflation.md"),
    ("Auction competition is making impressions more expensive", "play_auction_cpm_inflation.md"),
    ("Should I use target CPA or maximize conversions bidding?", "play_bidding_strategy.md"),
    ("How much should I change a target CPA at once?", "play_bidding_strategy.md"),
    ("Retargeting frequency is high and CTR is dropping", "play_audience_targeting.md"),
    ("Blended conversion rate fell after we moved budget to prospecting", "play_audience_targeting.md"),
    ("How should I structure a campaign performance report for a client?", "play_reporting_to_clients.md"),
    ("What is ROAS and how do I know if it is profitable?", "def_value_metrics.md"),
    ("How is CPA calculated and what drives it?", "def_conversion_metrics.md"),
    ("What does CPM mean?", "def_delivery_metrics.md"),
    ("How are CTR and CPC related?", "def_engagement_metrics.md"),
    ("Why should I not average daily conversion rates?", "def_data_quality_and_attribution.md"),
    ("Are the last few days of conversion data reliable?", "def_data_quality_and_attribution.md"),
    ("Revenue is not tracked, what should ROAS show?", "def_value_metrics.md"),
]
