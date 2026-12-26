"""
schema.py: the standard data contracts shared by every module.

This is the ONE place that defines which columns each hand-off table must have
(see "Modular Architecture" in CLAUDE.md). Modules never import each other;
they import this file and exchange these tables as files.

Each contract: name -> (folder inside the client's folder, required columns).
A table may carry extra columns, but never fewer.
"""

CONTRACTS = {
    # --- Data Ops writes these -------------------------------------------
    "ads_daily": ("standard", ["date", "platform", "campaign", "spend", "impressions",
                               "clicks", "conversions", "conv_value"]),
    "site_daily": ("standard", ["date", "platform", "sessions", "users", "transactions", "revenue"]),
    "dq_report": ("standard", ["check", "status", "issues", "what_it_checks"]),
    "dq_issues": ("standard", ["check", "status", "platform", "campaign", "date", "detail"]),

    # --- Optional Data Ops inputs (designed, not built yet; see CLAUDE.md "Data granularity") ---
    # Web analytics by channel: GA4 "Session default channel group", Adobe, etc.
    # Optional extra columns: campaign (utm_campaign), geo.
    "site_channel_daily": ("standard", ["date", "source", "channel", "sessions", "users",
                                        "conversions", "revenue"]),
    # CRM / offline results by the channel the lead came from (lead-gen and offline sales).
    "crm_daily": ("standard", ["date", "channel", "leads", "qualified_leads",
                               "opportunities", "deals_won", "deal_value"]),
    # Non-ad things that move sales: promotions, price changes, email sends, stock-outs, PR, launches.
    "marketing_events": ("standard", ["date", "event_type", "name", "value"]),
    # Experiments: one row per lift test (conversion lift, geo lift...). The test measured how much
    # extra result the campaign caused over the test window, with its uncertainty. Model 3 uses
    # these to calibrate what daily data can't pin down (e.g. brand search).
    # test_type: "holdout" (ads off for part of the audience/regions: informs the AVERAGE ROI) or
    # "budget_change" (spend raised or cut: informs the NEXT-DOLLAR ROI). spend_change: the change
    # in spend the test measured (a holdout: minus the spend it removed).
    "lift_tests": ("standard", ["test_id", "platform", "campaign", "start_date", "end_date", "target",
                                "test_type", "spend_in_test", "spend_change", "incremental_result",
                                "standard_error", "method"]),

    # The last days of the data that aren't finished yet (data_ops/recent.py, data reliability phase 4): pulled
    # before the day ended, or sales still coming in. The models leave them out unless settings.json says
    # "use_incomplete_days": true. Saved only when there are any.
    "incomplete_days": ("standard", ["date", "platform", "reason"]),
    # Daily exchange rates the client provides (data reliability phase 2): 1 from_currency = rate to_currency.
    # Data Ops converts every amount into the reporting currency (settings.json "currency") with them.
    "fx_rates": ("standard", ["date", "from_currency", "to_currency", "rate"]),
    # "Was this a promotion?" (data_ops/promotions.py, roadmap 3d): the questions still waiting for an answer and
    # those answered "not sure". kind: sales_jump / unexplained_up / unexplained_down / sale_no_jump. Shown as a
    # warning in "Ready to model?"; never part of data_version. Saved only when there are any.
    "promotion_questions": ("standard", ["week", "kind", "question", "status"]),

    # --- Measurement writes these -------------------------------------------
    # Every Measurement table carries `target`: results for revenue and for transactions
    # sit side by side, and saving one model + target never touches the other's rows.
    # roi = AVERAGE ROI (all results / all spend); mroi = MARGINAL ROI (return on the next 10%
    # of spend at the last 90 days' level), which budget decisions use. See measurement/common.py.
    # Every range (_low/_high) is a 90% range; range_type says what kind (see core/stats.py).
    "model_results": ("results", ["model", "target", "platform", "campaign", "roi", "roi_low", "roi_high",
                                  "mroi", "mroi_low", "mroi_high", "mroi_spend_level", "range_type",
                                  "contribution", "adstock_decay", "saturation"]),
    # Curves are always PER DAY (daily spend -> daily result), whatever the model's grain, so all models
    # line up on one chart; a weekly model converts with measurement/common.per_day.
    # Weeks every model misses in the same direction (trust check step 2); Data Ops turns them into
    # "was this a promotion?" questions. One row per target and week; miss = actual / predicted - 1.
    "unexplained_weeks": ("results", ["target", "week", "miss"]),
    "response_curves": ("results", ["model", "target", "campaign", "spend", "contribution"]),
    # data_version: fingerprint of the input tables the model was run on (see tables.data_version)
    # calibrated_on: the lift tests the model learned from ("" if none), so they're never shown
    # as independent evidence for that model.
    "model_fit": ("results", ["model", "target", "data_version", "train_start", "train_end",
                              "holdout_mape", "r2", "calibrated_on"]),
    # Readiness gate (measurement/readiness.py, data reliability phase 3): one row per check, run before any fit.
    # status pass / warn / fail; a fail stops every model. rows = how many failing rows; example = the first few.
    "readiness": ("results", ["target", "check", "severity", "status", "rows", "example", "fix"]),
    # "Can we trust this?" (measurement/trust.py): one row per check, before any model runs.
    # stage: data (step 1) / after_models (step 2); level: business / channel; status: green / amber / red; reason and suggestion are blank when green.
    "trust_check": ("results", ["target", "stage", "level", "campaign", "check", "status", "value", "limit",
                                "reason", "suggestion"]),
    # The top "what would help most" actions (measurement/trust.py what_would_help): at most 3, ranked.
    "trust_actions": ("results", ["target", "rank", "action", "channel", "why"]),
    # "What if" (measurement/pymc_mmm.py what_if_lift_test): how much an imagined test could narrow a channel's ranges.
    "trust_whatif": ("results", ["target", "action", "channel", "model", "measure", "before_mid", "before_low",
                                 "before_high", "after_mid", "after_low", "after_high", "reliable", "assumption"]),
    # One plain answer per channel for the channel manager (measurement/trust.py channel_advice).
    # verdict: grow / trim / keep / wait / paused; headline and why are ready-to-show sentences.
    "channel_advice": ("results", ["target", "campaign", "platform", "verdict", "headline", "why", "next_dollar",
                                   "spend_share"]),
    # One row per one-button refresh (src/refresh.py), shown on the app's "What to do" page.
    "refresh_log": ("results", ["refreshed_at", "target", "data_updated", "auto_fixed", "waiting_issues",
                                "models_run", "models_refused", "models_unchanged", "note"]),
    # One row per model, target and day: actual vs predicted (from the training fit), for fit charts.
    "model_predictions": ("results", ["model", "target", "date", "actual", "predicted", "is_holdout"]),
    # One row per model, target, day and component (each campaign, "promotions", "baseline"; a
    # non-additive model also saves "interaction"). The components of a day add up to the model's
    # prediction for that day. Feeds the revenue split, same-weeks lift-test checks and the AI copilot.
    "model_decomposition": ("results", ["model", "target", "date", "component", "contribution"]),
    # One row per model + target + lift test: what the model predicts the test would measure
    # (a holdout: the result lost while the campaign is off in the test's own weeks, per $ not spent),
    # with its 90% range. compare.experiment_check judges each test against this (2026-12-20, stats review #2).
    "model_lift_tests": ("results", ["model", "target", "test_id", "campaign", "measure", "roi", "roi_low", "roi_high"]),
    # One row per target + campaign: every model's ROI and range side by side, plus whether they agree.
    # Labels use marginal ROI (see measurement/compare.py for their exact meaning).
    "model_comparison": ("results", ["target", "campaign", "platform", "models", "mroi_min", "mroi_max",
                                     "ranges_overlap", "agreement", "evidence", "pays_back"]),

    # --- Forecasting & Optimization writes these (first draft) --------------
    # One row per target + channel: the test that would help this channel most (holdout / budget test /
    # measure the advised move / none), when, its spend and expected result change, and what it would settle.
    # Written by planning/test_planner.py (2026-12-20).
    "test_plan": ("results", ["target", "rank", "campaign", "test", "design", "start_date", "end_date",
                              "spend_change", "sales_change_low", "sales_change_high", "measure", "now_low", "now_high"]),
    "forecast": ("results", ["date", "model", "forecast", "low", "high"]),
    "budget_plan": ("results", ["model", "target", "campaign", "current_spend", "recommended_spend",
                                "expected_change", "guardrail_applied"]),
}


def columns(name):
    """The required columns of one contract, e.g. columns('ads_daily')."""
    return CONTRACTS[name][1]
