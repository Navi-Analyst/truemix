# Choosing the real brand for the demo (written 2026-12-21, before any model is run for it)

**Purpose.** Add one real brand from the Conjura dataset (Anderson 2024, CC BY 4.0) as a second client next to
the simulated Demo Shop, so visitors see TrueMix on real, messy data where nobody knows the answer.

**The risk this rule guards against:** trying brands until the results look good. The brand is picked by the
rule below from the data alone; no model results (including the earlier benchmark runs) are looked at to choose it.
Whatever TrueMix then says about it is shown as it comes out.

**Rule** (series "All Territories" only):
1. Sales in US dollars (the app shows $).
2. At least 730 days in a row, with no missing days; revenue (after discounts) at or below 0 on at most 1% of days.
3. Average revenue above $5,000 a day (a business big enough for an MMM).
4. At least 3 main channels (over 5% of ad spend each); ad spend between 3% and 60% of revenue.
5. No twin channels: no two main channels with a weekly spend correlation above 0.9 (they can't be told apart).
6. Spend that varies: each main channel's weekly spend has a coefficient of variation of at least 0.25.
7. Of the brands that pass, take the one with the **most days of data**; ties go to the higher average revenue.
8. Use the most recent 2 years (730 days) of that brand.

**How it enters TrueMix:** converted into the same platform-style export files a real client would upload
(Google Ads, Meta Ads, TikTok Ads, a site file and a daily average-discount file), then through the normal
pipeline: checks, fixes, models, advice. Conjura has no platform-reported conversions, so those columns are left
out of the exports (TrueMix never uses them for the models). Data-quality issues that need a decision are left
for the owner, as for any client.

**Shown on screen as:** "Real brand (Conjura data)", with the dataset credit, the licence and a note that the
files were converted. No answer key exists, so the pages that compare with the truth stay hidden.

## Result (2026-12-21, after the run)

- **6 brands passed the rule**; the one with the most days is `cb746966` (1,751 days, about $5.4K revenue a day; Autos & Vehicles, Parts & Services). Last 730 days: 2022-06-02 to 2024-05-31, Google only: PMax $309K, Search $43K, Shopping $40K (Shopping ended in January 2023, Google's Shopping → PMax migration). Revenue $4.39M, ad spend 8.9% of revenue, average discount 1.8%.
- **Data issues:** one, a 36-day gap in Shopping (2022-09-08 to 10-13). TrueMix suggested filling it; the source never records a $0 day and PMax was ramping up, so it looks like a pause. **The owner chose "keep as is".**
- **Models:** Model 1 and 2 miss the hidden weeks by 24% (a simple average of recent weeks: 13%); Model 3 by 7% and passed every sampler check; Model 4 was refused (19 divergences), which is the rule working. Return per $1: Models 1-2 say $4.7-12, Model 3 $1.1-1.4. The models clearly disagree.
- **Advice:** Google PMax and Google Search "Don't move money yet" (the models disagree); Google Shopping "Paused". First suggested step: a lift test on PMax (79% of spend).
- **Bug found by the real data:** Model 1 gave the stopped Shopping campaign a next-dollar return (a straight line has one at any spend), so the advice first said "Room to grow". Fixed: no recent spend means no next-dollar answer from any model; Shopping now shows "Paused" (test added).
