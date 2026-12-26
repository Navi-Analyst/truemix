# TrueMix work log

One entry per working day, newest first: what got done, decisions made, key findings, and what's
next. Written in plain English for the owner (and anyone reviewing the project's story). The full
detail of every change is in the git history (`git log`, or "Commits" on GitHub).

**Status at the end of 2026-12-23:** marketing review of the executive summary and the views done (`docs/marketing_reviews/2026-12-23-executive-and-roles-review.md`); fixes #1-#5 and #8-#10 applied (#7 not: Marketer stays the default); "Cut budget" planner mode and a "What changed" page added; 321 tests passing.

**Status at the end of 2026-12-22:** "Was this a promotion?" (roadmap 3d) built; Overview turned into a one-screen executive summary; a "View as" switch (Marketer by default, Analyst, Executive) shows each kind of user their pages; 316 tests passing.

**Status at the end of 2026-12-21:** AI explanations (option A, templates): marketing dictionary, question matcher, answers to all 17 questions and the Ask TrueMix chat page (plus "Ask about this channel" on Channel detail) built; results file for sharing dashboards built; value-of-a-new-customer calculator added; a real Conjura brand added as a second client; data reliability phases 1-4 built (restated pulls, units and currency, readiness gate, unfinished recent days); 297 tests passing.

**Status at the end of 2026-12-20:** Meridian (Model 4) days 3-5 done: met every frozen target on the demo; Heusch benchmark NOT passed (like Model 3); as a 4th planner voter it never loses money but gains less, so voters stay at 3. All 10 statistician findings applied; demo Meridian results pushed; test planner built (Experiments page); local Run page steps 1-3 (setup check, new files uploaded, data issues answered in the browser, run everything); 181 tests passing.

**Status at the end of 2026-12-19:** Meridian (Model 4) design frozen, its own environment installed, prior checks, quick run, rebuild check and leakage test done (days 1-2 of 5); About this demo page added; 116 tests passing.

**Status at the end of 2026-12-17:** the app is online at https://truemix.streamlit.app/ (private until shared); README written; Model accuracy, Channel detail, Experiments and Data preparation pages added; marketing review must-fixes, demo profit margin and What to do headline applied; 108 tests passing.

**Status at the end of 2026-12-16:** roadmap step 5 (models) in progress: Models 1–3 built; outside tests not passed
yet. Roadmap step 6 (budget planner) has a first version: careful shifts (at most 10%) within the same total budget, on its
own app page, with the user's own limits per campaign and an "Add budget" mode. The app's first page, "What to do", shows one answer per channel to channel managers. 92 automatic tests passing. The app has a business look with an Overview home page and a Business settings page (profit margin).
Versions are on GitHub (private: github.com/Navi-Analyst/truemix).

---

## 2026-12-25

**Done**
- **90-second demo video** (83 s, light mode, desktop size) opening on the brand-search hook as a title card ("Google Ads says $3.92 per $1, the answer key $3.00, two standard models about $0.50: which do you trust?"), then four models side by side, What to do, the budget planner, the test plan, model accuracy and the honest limits. Saved with captions and a timed voiceover script in Documents\TrueMix-video (not in the repo).
- **README:** a short animated tour at the top (`docs/images/truemix-tour.gif`, 7 frames from the video, 0.7 MB), an "About this project" note (made-up and public data only; no employer code, data or methods), units on the average-return errors ($ back per $1); the write-up's table got the same units.

- **Executive is now the default view** (a first visit opens on the one-screen Overview; the switch reads Executive, Marketer, Analyst).
- **MIT License** added (`LICENSE`, holder Navi-Analyst); the README says the included Conjura data keeps its CC BY 4.0 license.
- **The 90-second video is on YouTube (unlisted): https://youtu.be/VeMZHXlE0ro**, linked from the README and the write-up. Voiced with text to speech in Clipchamp; a timed Windows-voice draft (`voiceover_david_90s.wav`) is kept in Documents\TrueMix-video.

- **Repo split:** the old repo was renamed and made private (full history and working notes); a clean public copy with a fresh history is made by `tools/publish_public.py` (cleans the personal notes, refuses to publish if any remain). The online app now runs from the public copy, so a change reaches visitors only after publishing.
- **"Ready to go public" marketing review** (13 findings: 3 blockers, 6 should, 4 nice). Applied the blockers and #4-#7, #9: what TrueMix is plus links on the online landing page; no green "pays for itself" without a margin (real brand); honest trim-claim wording (any trim matches the answer key at the $2 break-even; YouTube is the miss); live test dates and no dates from old data; Cut budget first for executives; "Models expect" on the planner tile; every range says what it is; narrower real-data claims. All tests pass.

- **Review polish #10-#12:** the Overview's trust card puts each light on its title line with the text full width; "4 channels · 61% of ad spend"; full dates with the year ("Data 25 Nov 2024 – 24 Nov 2026", "Updated 22 Dec 2026"); What changed says its % is on full weeks; the waterfall axis reads $9.5M; a new README Overview screenshot with the intro box; the GIF's first frame without the mouse cursor. #13 (story first on phones) left as is.

**Decisions**
- Resume and LinkedIn advice reviewed: don't call TrueMix "open-source" while the repo is private with no license; say four models (incl. Google Meridian); "never lost money" applies to the careful same-budget plan only.

**Next**
- Owner: fill in the GitHub About box (text in the 2026-12-25 chat); the GitHub command-line tool isn't installed here.
- Early January: decide on making the app and repo public; LinkedIn post pinned in Featured; outside expert review.

---

## 2026-12-23

**Done**
- **Bug fixed (found while recording the demo video): the chosen client fell back to the Demo Shop** on the second page change, because each page's client selector briefly reported its default. The choice is now kept apart from the selector (`style.client_picker`); a test covers it. Affected anyone switching clients online, too.
- **Marketing review** of the Overview executive summary and the "View as" switch (screenshots of every view). Applied, owner's choice ("stay in marketer for now"):
  - **#1 (a bug):** a view's home page lost its own address (Overview was "Page not found" from a link in the Executive view). Now every page keeps its own address in every view, and the bare address forwards to the view's home page.
  - **#2:** "What would make us surer" now names what's unsure and what the test would tell you, from the test plan (Prospecting Broad: models agree the next $1 is below break-even, not on what it earns overall, $0.58-$3.71; a 4-week holdout, 28 Dec-24 Jan, sales about $7.0K lower while it runs, afterwards about $1.05-$2.01). "What to do now" notes that Search Brand's own lift test says it pays overall ($3.44); only the extra spend doesn't.
  - **#3:** the Agreement row says what the models agree on (the next $1) and where they differ (what channels earned so far, widest Search Brand $0.44-$3.61), amber above a 2x spread.
  - **#4:** one sentence above the cards: at the 50% margin the ads as a whole probably don't pay for themselves on the first purchase ($1.25-$2.15 per $1, break-even $2.00), with a link to the value of a new customer.
  - **#5:** the moves in dollars: up to 10% each, about $13K a month could come off 4 channels.
  - **#8:** the Data line names its point (spend hardly changes on 4 channels; on the real brand, 5 weeks may be unrecorded promotions); the readiness fix tells read-only visitors the analytics team confirms them on the Run page.
  - **#9:** promotion questions show the usual discount ("against a usual 0.1%"), are grouped under plain headings and shown by date (still chosen biggest first); one date style everywhere ("week of 14 Nov 2022").
  - **#10:** "Ready to model?" shows the flagged checks first and folds the passes into "11 checks passed"; zero counts hidden; plain campaign names and words ("PMax Shopping: moves only about 26% week to week"); the Data status tile says what it covers.

- **Budget planner: "Cut budget"** (we have to cut X%, where?). Pass mark written and committed before it ran (`docs/benchmarks/2026-12-23-budget-cut-plan.md`): **not passed**. The models' own cut beat an even cut in 22 of 23 datasets (revenue lost per $1 cut: 2.06 vs 2.90; best possible 2.02) but lost on the demo (−$56 a day at a 5% cut), because every model cuts YouTube, truly the channel where money works best. So the page starts from an even cut, lets you type your own and shows the revenue and profit impact of both (demo: 5% = $11K a month out, revenue −$13K to −$16K a month, profit +$3.1K to +$4.4K at the 50% margin).
- **New page "What changed"** (Executive and Analyst views; linked from Overview): why revenue moved vs the period before or the same weeks a year earlier, driver by driver (each channel, promotions, baseline, not explained), as a waterfall per model and a table with ranges across the models. Demo, last 12 months vs the 12 before: revenue +$1.39M (+16.9%); ads +$0.68M to +$0.75M; baseline +$0.63M to +$0.73M; promotions +$6K; not explained −$18K to +$8K.

- **README refreshed:** new screenshots in each page's natural view (11), a "One app, three views" section, a "Data problems it catches" table, a "What TrueMix does and doesn't do yet" comparison with established commercial MMM platforms, the budget planner's three modes and their honest grading, 320 tests, the real Conjura brand credited as the second client, built items out of the roadmap.
- **Write-up refreshed** (`docs/WRITEUP.md`): the executive view and What changed, the add and cut grading ("usually better isn't good enough when someone acts on it"), "Ask, don't guess" (promotion questions, readiness check), the real brand where the models clearly disagree, 320 tests, an updated What's next.

**Decisions**
- Marketer stays the default view (review #7 not applied).
- Budget cut: no suggested cut (the rule written before the run).
- Scenario planner: the budget planner's same-budget and add-budget modes are the scenarios today; saved scenarios and goal-based planning later. Flight planner and macroeconomic inputs: Phase 2 (macro as an optional file of 1-2 series per business type, kept only if it improves hidden-weeks accuracy without making the returns unstable).

**Next**
- Record a 90-second cut of the demo video (overview, What changed, What to do, Experiments, end card), about 20-25 minutes; the 4-minute version, its captions and voiceover script are in Documents\TrueMix-video.
- Owner: reboot the online app (client-choice fix); read the voiceover in Clipchamp.
- Early January: decide on making the app (and possibly the repo) public, LinkedIn post with the video pinned in Featured, outside expert review; landing page later.
---

## 2026-12-22

**Done**
- **"Was this a promotion?"** (roadmap 3d, `src/data_ops/promotions.py`, a new card on the Run page). An unrecorded sale is the biggest accuracy risk: the models give its sales to the ads. TrueMix now asks about:
  - weeks whose sales jumped at least 30% above the usual level, with no promotion recorded and no ad-spend rise to explain it (checked at upload);
  - weeks no model explains (after the models run; the trust check now saves them);
  - recorded sale weeks where sales didn't move ("did it run?").
  The person answers with buttons: a promotion (with its discount, or the usual one), something else (a launch, an outage...), no, or not sure. TrueMix never decides on its own and never offers a plain "ignore". Confirmed answers change the promotions data, so the models re-run; "no" and "not sure" change nothing. At most 5 questions, biggest first; holiday weeks left out. Unanswered weeks appear as a warning in "Ready to model?" and never block a run.
- 15 new tests; 312 passing.

- **Executive summary on Overview** (owner's request: "only the important KPIs"): the four revenue tiles (return per $1 now shows the $2.00 break-even next to it), then three cards: What to do now (demo: trim 4 channels, 61% of spend; keep 3), What would make us surer (a lift test on Prospecting Broad), Can we trust this? (data ready with 1 point to keep in mind; the models miss hidden weeks by 1.6-1.9% vs 13.9% for a simple guess; 4 models compared, none clearly disagree). The charts and channel table moved behind "Show the detail".
- **"View as" switch** at the top of every page: Marketer (default; opens on What to do, 6 pages), Analyst (all 12 pages, opens on Overview with the detail open), Executive (4 pages, opens on Overview). "Show all pages" brings everything back; links keep the view; switching opens the role's home page. Checked in the browser: 0 errors. 4 new tests; 316 passing.

**Decisions**
- Owner approved the rules before the build: holiday weeks left out (the models already allow for them); at most 5 questions.
- Currency on every screen: dropped for now (demo and real brand are both in dollars; the conversion itself works).
- Overview becomes the executive page (no extra tab). Default view = Marketer, so a recruiter's first screen is the plain answer per channel; the analyst depth is one click away. Role choice kept per browser tab and in the address, never saved (one shared online copy).

**Findings**
- The sample shop's promotions file is complete: nothing to ask. With 2 sale weeks deleted from it, both are asked at upload.
- Real brand: 1 jump (week of 14 Nov 2022: sales 34% up, ad spend up 9%) and 4 weeks with a higher discount but no sales rise. They wait for the owner's answers on the Run page (it's real data, so the answers are the owner's).

**Next**
- Owner: reboot the online app after this push; try the card on the Run page (the real brand has 5 questions).
- Then: demo video script (open in the Marketer view, then switch to Analyst and Executive) and write-up/README refresh (new screenshots with the switch); outside expert review in early January.

---

## 2026-12-21

**Done (evening)**
- **A real brand as a second client** ("Real brand (Conjura data)", `python -m src.make_conjura_client`), chosen by a rule written before any run (`docs/benchmarks/2026-12-21-conjura-demo-brand-plan.md`): a US car-parts shop, 2 years, Google only (PMax, Search, and Shopping until Jan 2023). One data issue (a 36-day Shopping gap): the owner chose "keep as is". Results as they came: the models clearly disagree (Models 1-2 $4.7-12 per $1, Model 3 $1.1-1.4; Model 4 refused), so PMax and Search say "Don't move money yet" and the first step is a lift test on PMax. Overview shows the dataset credit and "real data, no answer key". Mappings: platform conversion columns are now optional (Conjura has none; TrueMix never models them).
- **Bug found by real data:** Model 1 gave a stopped campaign a next-dollar return, so the advice said "Room to grow" for Shopping. Fixed (no recent spend = no next-dollar answer, "Paused"); test added. Demo results unchanged. 248 tests passing.

- **Data reliability, phase 1: restated and overlapping exports** (`src/data_ops/pulls.py`, ideas from the owner's earlier pipeline project, re-written for TrueMix: no code, data or names copied). When two exports cover the same day, the newest pull wins (platforms correct recent days); the older rows are set aside and counted. TrueMix knows when a file was pulled from a column in the file, a date typed in on upload, a date in the file name, or else when it first saw it (remembered, and flagged where it decides something). Loading again gives the same result; the same file under two names loads once. The Run page's upload preview says what a file would change before it's saved; Data preparation shows each file's pull date and what newer pulls replaced. Checked in the browser (newer export: 10 days restated; old export with its real date: the newer numbers stay). 20 new tests; demo data and results unchanged.

- **Data reliability, phase 2: units and currency** (`src/data_ops/units.py`). Google's API reports cost in millionths ("micros"): a mapping now says which column to divide, and only that column changes; a micros column without a rule is flagged. Exports in another currency are converted into the reporting currency (chosen on Business settings, default USD) at each day's rate from an exchange-rate file the client adds. A missing rate is never guessed: the new "Currency and units" check fails, can't be kept as is, and nothing is published until the rates are added. 10 new tests (278 passing); demo unchanged.

- **Data reliability, phase 3: "Ready to model?" gate** (`src/measurement/readiness.py`). Before any model fits, TrueMix checks the data the models would get. Six problems stop every model, each with the rows and the fix (missing sales days, a week with no ad data at all, spend at $0 while ads still deliver, sales at 0 while visits continue, unconverted amounts, duplicate rows); four are warnings (under a year of data, spend that barely varies, channels that move together, a "sales" file that copies the platforms' claims). Shown on Data health and on the Run page right after an upload. Demo and real brand pass; the demo's 4 warnings are the same 4 campaigns the trust check flags. Also fixed: the budget planner showed "+inf%" for a stopped campaign (now "paused"). 290 tests passing.

- **Data reliability, phase 4: unfinished recent days** (`src/data_ops/recent.py`). The newest days of an export are often not finished: pulled before the day ended, or sales still being counted. Both look like a sudden drop at the end. TrueMix now finds them (using the pull times from phase 1 and the business's time zone, or sales under half of a usual same weekday while spend is normal), leaves them out of the models by default, says which days and why in "Ready to model?", and has a "Use them anyway" switch on the Run page. Checked in the browser. 7 new tests; 297 passing; demo and real-brand fingerprints unchanged.

**Decisions**
- Data reliability work (restated pulls, units and currency, a readiness gate, incomplete recent days) in 4 phases, each stopping for the owner's OK. Owner: catch as many data issues as possible at upload, the rest after the models run. Later the same night the owner said to run all four without stopping; each phase was still tested and committed on its own.

**Next (data reliability)**
- Owner: review phases 1-4 (how to try each is in the morning summary); reboot the online app after this push.
- Possible follow-ups: show amounts in the reporting currency instead of "$" on every screen; "was this a promotion?" (roadmap 3d).

**Done**
- Answers to all 17 questions of the marketing dictionary (`python -m src.copilot.answers [client] [campaign] [question]`, or `... [client] [question]` for business questions), each from a facts sheet of saved results, number-checked:
  - per channel: should I spend more or less, why, what each $1 brings back (average and next $1 per model, cost per extra order when the target is orders), break-even and saturation points, revenue it brings in and what switching it off would lose, how long it keeps working (days until half and 90% of the effect has faded, comparable across daily and weekly models), the platform's own number vs TrueMix, which test would settle it (cost, expected sales change, what it settles);
  - business: where extra budget is safe (never suggests a split: the planner's even-spread rule), which channels are worth it (an order only where every model agrees), sales without ads, what promotions added, can I trust this, what changed since the last refresh, is my data okay; plus definitions from the dictionary.
- 189 tests passing (every question answered for every demo channel; wording rules; no number that isn't in the saved results).
- **Ask TrueMix page** (menu Insights): type a question in your own words; TrueMix says how it read it ("I read this as: …", with the words it recognised), answers, and offers up to 2 other readings as buttons; asks "Which channel?" with buttons when a question needs one (e.g. "facebook" = 2 campaigns); says plainly when a topic isn't answerable yet (forecasts, creatives...). Also a question list you can type into, example questions, "Start over" and the marketing dictionary. Channel detail ends with **"Ask about <channel>"** (the 9 channel questions answered in place). Checked in the browser: 0 errors. 194 tests passing.
- Owner's test "Did we breakeven in facebook channel?" got no answer (it asked which campaign, and read it as "how much more can I spend"). Fixed: a new question **"Is it paying for itself?"** (the money already spent: each model's average return per $1 against break-even; a holdout lift test leads when there is one; then "budget moves follow the next $1"), and a platform word now answers every campaign on it (up to 4). Demo: Facebook's Retargeting DPA "Yes, by your lift test" ($2.57 vs $2.00), Prospecting Broad "Not clear" (models $1.16-$2.20); Search Brand "Yes, by your lift test" ($3.44) although 2 of 4 models say below; YouTube "Probably not" (all models' middles $1.08-$1.32). Matches the answer key on the tested channels. 200 tests passing.
- Owner's test "How much more can I spend in facebook?" was read as saturation ("when does extra spend stop doing anything"); "how much more can I/we spend" now means the break-even question. The "Or pick a question" row starts with **About** (your business as a whole, or a channel; always usable, it used to be greyed out until a question was picked), then lists only the questions that fit, with the channel's name filled in. 203 tests passing.

**Findings (demo)**
- Search Brand: the models disagree a lot on what it brings in ($11K-$68K a month); half of its effect fades within 1-4 days.
- The order between channels is clear only for 5 pairs (e.g. Search NonBrand ahead of Search Brand); no channel is clearly above the $2.00 break-even for its next $1, so the extra-budget answer says extra money may not pay for itself at a 50% margin.
- Sales without ads: 37%-62% of revenue depending on the model, the main reason the models' returns differ.

**Next**
- **Results file** (owner's request): the analyst runs the models on their PC, then Run page → **Share the dashboard** → Download (one .zip; demo 0.7 MB; no model files, no replaced exports). In the online app, **Data → Open a results file** shows every page for that client, as a private copy only that browser tab sees ("Demo Shop (sample data) (opened file)"), deleted on Close, after 2 hours unused, or when the app restarts. Anything that isn't a sound TrueMix results file is refused in plain English (not a zip, wrong label, newer version, unexpected or escaping file names, too large, incomplete). Checked in a real browser: download → a second, separate visitor opens it → full Overview; the first visitor never sees it; Close deletes it. The menu now always lists every page (it had started hiding 3 behind "View more"). 235 tests passing.
- **README refreshed:** four models (Meridian added), a brand-search table (platform $3.92, models without the test $0.44-$0.56, with it $2.96-$3.61, the test $3.44, truth $3.00), a 4th idea (your data stays with you: models on your PC, dashboard shared as a results file), new pages (Ask TrueMix, Run, test plan, Open a results file), Meridian's demo and Heusch results in the honest status table, 9 new screenshots, how to start with TrueMix.bat.
- Owner's questions: other public data (real ad spend + sales data are rare; Conjura stays the one good open source; the libraries' own example data are synthetic); **industry templates with lifetime value** (subscription, loans, cards, insurance: break-even = lifetime profit per new customer, not $1 / margin). Suggested a break-even calculator by business type on Business settings (about 1 session) now and full industry support (CRM data, models on new customers) in Phase 2; owner to decide.
- **Value of a new customer** (Business settings, owner's request): pick a business type (online shop one-off or repeat buyers, subscription, loans, credit cards, insurance), answer a few plain questions (example values filled in), and TrueMix shows the lifetime profit of one new customer = the most worth spending to win one, with a cautious and hopeful case and every step of the sum. Examples: a credit card $1,701 ($1,241-$2,176); a loan $931; a subscriber $343; an insurance policy $596, but it loses money if claims run 25% higher (shown as a warning). Shown only for now: the advice keeps using the profit margin until TrueMix can count new customers (CRM data, Phase 2). 247 tests passing.
- **Write-up** (`docs/WRITEUP.md`, linked from the README; for hiring managers and analytics leaders): the problem (platforms over-claim; fit isn't the right answer; budgets depend on the next dollar), what was built, 7 key decisions and why, honest results (demo table, brand search, benchmarks not passed), 5 lessons, how it was built (AI coding assistant + 4 layers of checking). Every figure checked against the saved results and the answer key. Owner to review the wording, especially "How I built it".
- **Decision:** the chat is paused as built: most MMM tools already have an AI chat, so it isn't what sets TrueMix apart. Back to the differentiators.
- Owner: reboot the online app after this push (a new page was added), then try Ask TrueMix with your own phrasings; any question it misreads becomes a new test and a dictionary entry.
- Then, from the list: "was this a promotion?" (roadmap 3d), marketing review #7-#10 and #12-#14, the write-up and demo video. January: Conjura brand as a second client, Meridian Conjura round 2.

## 2026-12-20

**Done**
- Meridian day 3: its results go into the same five tables as every model (average and next-dollar return per $1 with 90% ranges, "before any data" columns, how much the data taught it, response curves, weekly predictions, revenue split).
- One set of convergence rules for Models 3 and 4 (shared code); Meridian skips BFMI only (approved). Retries for divergences only: 0.9 -> 0.95 -> long adaptation -> refuse (tested).
- Plugged in: the one-button refresh (Model 4 where its environment exists, revenue only), the trust check (Meridian without the lift test is a check run only), the comparison, every app page (one model list), chart colours and names.
- Full runs on the demo: calibrated and uncalibrated both passed every rule first time (0 divergences, R-hat 1.000, about 1.6 min and 1.3 GB each).

**Findings**
- Hidden weeks: Meridian 1.6% off on the same 12 weeks as the others (Models 1-3: 1.6-1.9%; simple guess 13.9%).
- The lift test moves Meridian's Search Brand from 0.96 to 3.61 per $1 (Model 3: about 1 -> 3).
- With four models, What to do's answers are unchanged (4 trim, 3 keep).
- Search Brand's "how much the data taught it" is above 1 for Meridian (its lift-test starting guess covers only the 4 test weeks): to explain in the day-4 review.
- GitHub had a Codespaces file (.devcontainer) added from the Streamlit site; merged, harmless.

- Day 4, demo vs the frozen targets: all met (hidden weeks 1.6%; Search Brand 3.61 with 3.0 inside its range; average-return error 0.46 vs Model 1's 0.74; truth inside 7 of 7 and 6 of 7). YouTube's next dollar missed (0.55 vs a true 1.62), as the design review predicted.
- Shape-rule sensitivity run: did not sample with the lift test (recorded as such).
- Statistician results review: 2 must-fix (the "how much the data taught it" number isn't comparable for Meridian; the lift-test check should measure the go-dark loss, which would make LT-002 "consistent"), 5 should-fix.
- Day 5, Heusch: NOT passed. Meridian passes its checks in 3 of 10 versions (with or without the test; Model 3: 1 and 0) and, where it does, is no closer to the truth than its own priors. Same pattern as Model 3: the PLA test fixes PLA and the excess moves to Meta. Two different libraries failing the same way points at the data, not at one model.
- Planner with Meridian as a 4th voter: never loses money (23 of 23) but gains less where it votes ($8,852 vs $10,324 a day); demo unchanged.

- Statistician fixes applied (owner: "apply all"): every model now predicts what each holdout lift test should measure (sales lost while the ads are off, per $ not spent; new table `model_lift_tests`). With that yardstick the independent test LT-002 agrees with both PyMC-Marketing and Meridian; before, both looked "too high". "How much the data taught it" is now measured the same way for every model (Search Brand: "A lot (from the lift test)", was "Mostly assumption").
- Owner's questions answered: what failing Heusch means (the data, built so spend follows demand, can't reveal true returns; two libraries agree; the safety checks refused rather than guessed), and why neither dropping odd data nor an AI-picked mixed model fixes it (new information does: lift tests, planned budget changes, prices).

**Decisions**
- Planner voters stay at Models 1-3 (benchmark + statistician agree).
- No "hybrid" model: the range across models and the all-agree planner are the honest combination; AI explains disagreements, it doesn't pick numbers.

- Test planner built (owner's choice): one runnable test per channel on the Experiments page (holdout, budget test, or "measure the move" the advice suggests), with dates that skip holiday periods, budget changes run one after another, spend and expected sales change, and what each test would settle. Demo: a 4-week holdout on Prospecting Broad first (its range $0.58-$3.71 would narrow to about $1.05-$2.01), then 3 more holdouts, budget tests on Retargeting and Search NonBrand, Search Brand's trim measured.
- Answered: how the tool asks about data gaps today (command line only; in-browser questions not built yet), why the advice is 4 trim / 3 keep (the 50% demo margin set on 17 Dec, unchanged by today's runs), and Model 1 is on every page.

- Local Run page, step 1 (owner: "proceed"): double-click TrueMix.bat to start TrueMix on this PC only (127.0.0.1; checked: no network address). The Run page checks the PC is ready (9 checks; all good on the owner's PC: Models 3 and 4 ready, 16 GB disk, 17 GB memory) and runs everything with one button and live progress; tested with a real click (about a minute when the models are up to date). Hidden on the online demo and in a plain `streamlit run`.

- TrueMix.bat fixed (a bracket in a message made Windows close the window at once); owner confirmed it works.
- Run page step 2: data issues answered in the browser. Each waiting issue shows the problem, the suggested fix and why, with "Apply the fix" / "Keep as is"; saved exactly like the command line. Checked on a temporary copy of the sample shop with its decisions removed: 5 issues to answer, 3 duplicate rows left to the automatic fix.
- Run page step 3: add new data files. CSV exports only (the loader reads CSV; an Excel file is refused with "save it as CSV"), up to 200 MB. Each file is previewed before saving: which platform, rows, dates, anything odd; unrecognised or unreadable files are refused. Names are cleaned (no folders, no odd characters, no names Windows reserves). When the client already has a file for that platform, the page offers to replace it (suggested when the new file covers all its dates; the old file moves to data/_replaced, which TrueMix never reads, git-ignored) or add it alongside (e.g. a new month). Checked with a real upload in Chrome on a temporary copy of the sample shop. Then (owner's question after uploading the raw Conjura file, correctly refused): a "What files TrueMix expects" guide on the card: the rules (one source per file, CSV, daily rows, name after the source, keep the platform's column names, plain numbers, a year of history) and a table per source built from the mapping files the loader uses.

**Next**
- AI explanations (roadmap 7), owner's choice: option A, templates only (design docs/designs/2026-12-20-ai-explanations-design.md). Built: "Why this advice?" per channel (`python -m src.copilot.explain [client] [campaign]`): facts sheet from saved tables + template + a check that no number appears that isn't in the facts; 8 tests. The rule for check-only model runs moved to src/core/models.py (shared). Owner's choices: a chat box that answers only from TrueMix's own answers (no AI), and a marketing jargon dictionary. Built: config/glossary.json (18 ideas, ~300 everyday terms, channel nicknames, 17 questions, topics not answerable yet) and the rule-based matcher (src/copilot/understand.py); 26 of 26 everyday phrasings land on the right question and channel; 31 new tests. Answers built (owner: "start with break-even and saturation"): `python -m src.copilot.answers [client] [campaign] [question]`. From each model's response curve: the break-even point (where the next $1 falls below break-even for good) and the saturation point (where it falls below a tenth of its best), monthly, vs today's spend and the most spent over 4 weeks (beyond that: "the models' guesses"); the Simple baseline is a straight line and says so. Demo: Search Brand past break-even for every model, PyMC-Marketing puts it at its saturation point; Search NonBrand the models disagree ($32K-$68K a month vs $45K today). Spend today / highest 4 weeks moved to src/core/spend.py (shared with the planner). The online app crashed after the Run page push (old code still loaded on Streamlit Cloud); fixed by the owner rebooting it.
- Next session: answers to the other questions (advice, return, contribution, carry-over, platform claim, next test; then the business questions), then the Ask TrueMix chat box on the app.
- Owner: try the Run page's "Add new data files" (double-click TrueMix.bat).
- Later: "was this a promotion?" (roadmap 3d); test planner power check; reading finished tests back in.
- January (owner's decision 2026-12-20): add one real Conjura brand as a SECOND client next to the demo (never replacing it: the demo holds the answer key), brand chosen by a rule written before looking at results, labelled "real anonymous brand, no answer key" with the CC BY 4.0 credit (Anderson 2024, figshare); about 2-3 hours; alongside the Meridian Conjura round 2.
- Later for the test planner: check how small an effect each test could detect, and read a finished test's result back automatically.
- Then: run the whole setup on the user's PC (a "Run" page: setup check, data issues in the browser, run everything with progress); security plan in today's chat.

## 2026-12-18 and 12-19: About this demo page; Meridian design frozen, environment installed, first quick run

**Done**
- **Meridian design review** (statistician; `docs/stats_reviews/2026-12-17-meridian-design.md`): it read Meridian 2.3.0's code and test-ran it on a copy of the demo. Meridian can't share TrueMix's environment (it needs older pandas/numpy), runs on Windows in about 1-1.5 minutes and about 1 GB, and every test run had 1-6 divergences.
- **About this demo page** (new About menu section): the sample shop, where the data come from (our simulator; Conjura dataset credited, CC BY 4.0), the answer key per campaign (platform claim vs true return and true next $1), what was planted on purpose, and what the demo does and doesn't prove. Overview links to it for sample data only.
- **Meridian environment** `.venv-meridian` (2.4 GB, git-ignored) from `requirements-meridian.txt`, an exact copy of the statistician's tested environment.
- **Meridian day 1:** `src/measurement/meridian_fit.py` (runs inside the Meridian environment, reads a job folder, writes a report) and `src/measurement/meridian_mmm.py` (main environment: prepares the job with the same weekly inputs, frozen priors and lift-test prior; starts the fit; reads the answer). Frozen settings in `config/priors/meridian.json`, kept out of the business profile so they don't make Models 1-3 out of date. The lift-test list is now shared by Models 3 and 4 (`common.CALIBRATE_ON`).
- **Prior checks:** returns per $1 and ads' share fine; simulated weekly revenue failed (-1.66x to 3.67x the best week), mostly because of Meridian's loose control prior.
- **Quick run** (2 chains x 200 draws, nothing saved): 0 divergences, 54 s, 1.2 GB; Meridian's own hidden-weeks error 1.6%.
- 114 tests pass (4 new for Meridian's job).

**Decisions**
- Owner approved all six Meridian calls (2026-12-18): Meridian's default curve shape (no channel-type rule), Model 3's carry-over prior, a positive promotion prior, revenue only, refuse runs that still diverge after a long-adaptation retry (BFMI recorded as not available), Heusch now and the 39 real brands in January. Frozen in CLAUDE.md.
- Owner approved (2026-12-19), before any fit and without the answer key: Meridian's control and noise starting guesses 5 and 5 -> 1 and 1 (simulated weekly revenue now 0.17x-1.99x the best week; ads' share unchanged).
- Channel managers can't run models today; the product path is a paid server that runs everything after an upload (Phase 3). Colab can run the models but can't host the app.

- **Meridian day 2:** Meridian now hands back its draws as plain arrays; TrueMix's own rebuild of each campaign's weekly effect matches Meridian's to 8e-16 (checked after every fit; a drift stops the save). Meridian reports the starting guesses it built and a test confirms they equal the frozen ones. **Leakage test passed:** with random revenue in the 13 hidden weeks, their prediction moved 0.03% (limit 0.5%). 116 tests pass.

**Next**
- Meridian day 3 (results tables, convergence gate, compare / trust / planner / app names), day 4 (full runs and results review), day 5 (Heusch).
- Still open: rewording the leftover command-line captions; making the app public is the owner's call (nothing sensitive found).

---

## 2026-12-17

**Done**
- **README** for visitors (hiring managers, analysts): what TrueMix does, three screenshots, an honest table of what is and isn't proven, how to run it.
- **Online:** deployed on Streamlit Community Cloud at https://truemix.streamlit.app/ from the private repository. A clean copy with only the hosted app's four libraries was checked first (all 5 pages open, no modelling library loaded).
- **Read-only mode** for the online demo (`TRUEMIX_READ_ONLY` secret): no Save buttons, because every visitor shares the same files; on-screen changes still work. New test; 93 tests pass.
- Demo advice re-saved with the break-even wording (verdicts unchanged); old width setting replaced.
- **Market look** (Recast, Google Meridian Scenario Planner, Haus, Sellforte, Rockerbox, Mutinex, Lifesight, Cassandra): they have accuracy pages, goal-based planning, saved scenarios, experiment hubs, exports and chat; none advertises comparing several models, TrueMix's main difference.
- **Polish pass:** client display name ("Demo Shop (sample data)"), a quieter context line, hover notes instead of paragraphs, a period picker with "vs previous period" on the Overview, Black Friday and lift tests marked on the revenue chart, friendly model names in the charts. README screenshots refreshed. 93 tests pass.
- **Model accuracy page** (Insights menu): each model's miss on the same 12 hidden weeks next to a simple guess (demo: PyMC-Marketing 1.6%, simple baseline 1.8%, Robyn method 1.9%, simple guess 13.9%); actual vs predicted; a plain warning that fit doesn't prove returns (Search Brand $0.44–$2.96 across models that fit equally well); each model's checks; the answer key on the sample data, including PyMC-Marketing before seeing any data (same 7 of 7 inside, but a $0.80 miss vs $0.19). 95 tests pass.
- **Channel detail page** (Insights menu; also opens by clicking a channel's name on Overview or What to do): the advice, spend and returns, spend week by week with lift tests shaded, what each model credits the channel with, its response curve with "you are here" and the ±10% zone, each model's answer, the lift tests compared with each model, the platform's own claim (demo: Google Ads reports $3.92 per $1 for Search Brand; the models say $0.44–$2.96), and what would make the answer surer. 98 tests pass.
- **Experiments page** (Insights menu): the lift tests on record and their role (LT-001 taught PyMC-Marketing; LT-002 is the independent check), each test next to each model, a scorecard that only counts tests a model didn't learn from (demo: no model agrees with an independent test yet: PyMC-Marketing is higher than LT-002, the other two lower than both tests), which test would help most next (a holdout on Prospecting Broad, then a budget test), channels with no test yet, and how to add a test. 100 tests pass.
- **Data preparation page** ("How your data was prepared", Data menu, read-only): the files and how each was recognised, each platform's own columns mapped to TrueMix's, every issue found in the raw files with the suggested fix and the decision (demo: 9 issues, 8 fixed, the Black Friday spike kept as a person's call), and the tables the models receive. 102 tests pass.
- **Marketing-leader review** (`docs/marketing_reviews/2026-12-17-app-review.md`): trusted tone, but pages contradicted each other. Applied the 4 must-fixes, the jargon fix and the README update: the planner shows each channel's What to do answer and explains "Keep as is" shifts; lift tests appear next to the models (Search Brand: test $3.44, 2 of 3 models below it); one model set on every page (verdicts unchanged); the kept Black Friday spike counts as reviewed (Data health: All good); no "ROI" / "Model 3" on manager pages; README with 7 screenshots. 107 tests pass.
- **Demo profit margin 50%** (break-even $2.00): the demo's answers become 4 "Consider trimming" (Prospecting Broad, PMax Shopping, YouTube Awareness, Search Brand) and 3 "Keep as is"; all 4 trims are right by the answer key (true next $1: $1.52 / $0.81 / $1.62 / $0.94). Shows the tool can say "spend less".
- **What to do headline:** one sentence on top that adds the answers up and names the test that would settle the most. README screenshots refreshed. 108 tests pass.

**Decisions**
- Repository stays **private** for now; the app is shared separately. Before going public: a check of CLAUDE.md wording, the work log and reviews, a licence, and a scan of the history.
- Demo profit margin: **50%** (owner, 2026-12-17).
- **Interactive data flow moves to Phase 2** (owner, on Claude's recommendation): visitors' own copy of the sample files, fixes approved in the browser, live Models 1–2, Model 3 run in advance for each data version that changes the answer (matched by the data fingerprint). For now the online demo shows the pipeline read-only.
- **Order for the rest of Phase 1 (revised later the same day, owner):** Meridian first (about a week; it reuses Model 3's groundwork) → Colab notebook (1–2 days) → AI explanation layer (full version if time allows, at least the minimal one: facts pack, "Explain this" buttons, number check) → write-up, video, resume bullets, outside expert review.
- **AI layer costs (estimate, Anthropic price list):** about 3–4 cents per explanation on Claude Opus 5.5, so testing until January is roughly $10–20. Billed to a separate API (Console) account, not the Claude subscription; a monthly spending limit is set there. Explanations are written in advance and saved, so online visitors cost nothing; a free-question page would be off or capped online. Still to decide: engine (Claude API recommended), full vs minimal, and whether "no paid AI APIs" applied only to brand-health sentiment.
- **Online app size:** it installs only 4 libraries and reads saved results (about 12 MB for the demo); Model 3's posterior files (about 131 MB) stay on the owner's PC.

**Next**
- **Meridian design review** (statistician) started at the end of the day but stopped when the owner logged off (near midnight). Next session: restart it first (its report goes to `docs/stats_reviews/2026-12-17-meridian-design.md`), then read the summary, the owner approves the decisions and freezes the priors and targets, then build Meridian.
- Owner checks the online app (all pages, lock note on Business settings) and decides who can see it.
- Owner picks from the remaining review findings (#7 planner gain tile, #8 period labels, #9 revenue bridge / $ from ads, #10 60-second tour); then the AI explanation layer (roadmap 7). Later: saved scenarios, goal-based planning (pass mark first), $ limits per platform, an executive PDF, the forecast.
- Guardrail examples from the owner; later the "before going public" check.

---

## 2026-12-16

**Done**
- **Budget planner** (`python -m src.planning.optimizer`): keeps the total budget and splits it across campaigns: one plan per model plus a **consensus plan** (a move is kept only if every model expects a gain). Limits: at most ±10% per campaign, never above the most a campaign has spent, at most 60% of the total, minimums, and "Don't move money yet" campaigns stay put. Limits live in `config/guardrails/ecommerce.json` (kept out of the profile file, so changing a limit doesn't make model results out of date).
- Graded on the true curves of the demo and of the 22 Heusch datasets (`python -m src.benchmark_planner [--careful]`), with plans and pass marks committed before each run.
- New app page **Budget planner**: the careful shifts per month, in plain words, with no promised gain; each model's own plan behind a button. The refresh now updates the plan too.

**Decisions**
- First version (±30%) failed its pass mark, so the owner chose: test more cautious versions on the demo AND on Heusch, with the choice rule written in advance. Rule picked **careful (±10%)**, now the default.
- Model names on screen ("Robyn method (Python version)", "PyMC-Marketing", later "Google Meridian") agreed in principle; the change is for later.

**Findings**
- ±30% plan on the demo: −$10/day under the truth (best possible +$351). Right direction for 5 of 7 campaigns, but all three models agree to cut YouTube, truly the best next dollar. Agreement doesn't protect against a shared mistake.
- Careful (±10%): never lost money in 23 of 23 datasets, median 96% of the best possible gain; demo +$86/day. "Sure" (only moves every model is sure about) also passed but moved nothing in 3 datasets (91%).
- The models promise 2–13 times the gain that really comes, so the page never shows a predicted gain.
- Honest limit: Heusch is an easy test (3 channels); everything is still on made-up data.

- **Owner's request (evening):** own limits per campaign (keep fixed, e.g. a Direct Mail contract; max increase / decrease), an **"Add budget"** mode (where should 5% more go?) and the impact on the target. The target is **revenue measured on the site** (GA4), or orders; never the platforms' claimed conversions.
- "Add budget" graded before showing (`python -m src.benchmark_planner --extra`): the models' pick beat an even spread in 22 of 23 datasets ($3.53 vs $2.88 back per extra $1) but lost $400/day in one (a faulty promotion calendar misled them). **Pass mark not passed**, so the page starts from the even spread, lets the user type their own split and shows each model's impact, without suggesting a split.
- Page rebuilt: limits table (savable), two modes, impact as a monthly range and % of revenue. 82 tests pass.

- **Professional redesign** (owner: "like an MMM product", business look): navy sidebar with logo, menu in sections (Insights / Planning / Data), a context line on every page, friendly campaign and model names (Robyn method (Python version), PyMC-Marketing), short amounts ($219K). **New Overview home page**: headline numbers as ranges across the models, revenue split week by week, return per channel with ranges, channels table. Budget planner: today-vs-suggested chart, KPI tiles, download plan (CSV), limits in a panel. Unfinished pages hidden; page-address bug fixed. Checked with screenshots (light and dark). 84 tests pass.
- Guardrail ideas for later (owner will bring real examples): profit margin / target ROAS, $ minimum and maximum per channel, platform caps, phasing changes over 2–4 weeks.

- **Profit margin** (owner: "start with the profit margin"): new **Business settings** page; break-even = $1 ÷ margin (40% → $2.50 back per $1), or $1 when none is set (and the page says that ignores product costs). Used by the comparison's "pays back", the What to do advice, the ROI charts, the context line on every page, and the planner's new **profit line**. When the planner moves money into a campaign that What to do says to trim, a note explains why both can be right. 92 tests pass.
- Finding: on the demo, every "trim" call at margins of 65% and 50% matched the answer key; at 40% all 7 campaigns truly return less than $2.50 per extra $1, and 5 of 7 get "Consider trimming" (the other 2 "keep": the models can't tell).
- Decision left to the owner: the demo has **no margin set**, so it keeps showing $1 break-even (I didn't pick a value that would change how the demo looks).

**Next**
- Owner: choose whether the demo gets a profit margin (and which).
- README + deploy to Streamlit Community Cloud; then the marketing-leader review of the app; guardrails once the owner brings examples.
- Then: the screen names for the models, a refresh button inside the app, README and deployment.

## 2026-12-15: longer Model 3 run made the default; "can we trust this?" check, step 1

**Done**
- Timed Model 3 for real clients: about 0.5–2 minutes per run on this PC (the longer run adds 10–40 seconds),
  0.5–1.5 GB of memory, so it runs on the owner's PC or Colab, not the free app server.
- The longer run is now the default for real clients (`--full`); the demo stays on its frozen 1,000-draw run.
- Built step 1 of the "can we trust this?" check (`python -m src.measurement.trust`): green / amber / red per
  channel and for the business, with a plain reason and a suggestion. Rules written down before running it.

**Decisions**
- Owner: longer run as the default; build the trust check next, including a ranked list of data that would help.
- Data that would help most, in order: lift tests, promotions/prices, spend that varies (budget tests), missing
  channels, other events, longer history, regional data, profit margin (for the decision, not the ROIs).

**Findings** (details: `docs/benchmarks/2026-12-15-trust-check-results.md`)
- It catches steady spend (Heusch steady versions 67% red vs 0%), noisy small brands (49% vs 17%), tiny and twin channels.
- But for channels above 3% of spend it barely predicts where Model 3 learns little (25% vs 17%): checks after
  the models are needed for that.
- The sale-week rule misfired on real brands whose discount is above zero every day; fixed (owner approved): a sale week
  now needs a discount at least 5 points above the brand's usual week. Real channels flagged: 24–31% (before: 58–67% of a few).

- Trust check step 2 (after the models), rules written before running: on the benchmark with an answer key, warned
  channels are further from the truth (green 123%, amber 172%, red 210% error); unexplained weeks catch a faulty
  promotion calendar (6.4 vs 1.1 weeks). But warnings don't predict unstable answers on real brands, and half of
  real channels end up red: too many to be useful yet.
- Bug fixed: an all-digit data fingerprint (about 1 in 40 clients) made good results look out of date.

- Owner approved: red now means "don't move money on this until it's resolved" (real channels red 50% → 27%), and a
  top-3 "what would help most" list (usually a lift test on the most uncertain big channel, then unexplained weeks).

- Step 4a: "what if" for the suggested lift test (`--what-if`). Checked against the demo's two real tests: the estimate
  of how much a test narrows the average-ROI range came within 1.5x of reality (1.28x and 1.45x, on the cautious side).
  Demo: a holdout on Prospecting_Broad would narrow its average ROI a lot but its next-dollar ROI barely, which is why a
  budget test is also suggested.

- Step 4b: "what if" for the weeks no model explains. On the benchmark with a faulty promotion calendar, treating those
  weeks as one-off events moved ROIs towards the correct-data answer in 81% of cases and cut Model 1's error against
  the truth from 347% to 210%. When nothing moves, TrueMix says the question isn't worth the user's time.
- New input rule: one-off events (launches, outages, stock-outs) become controls in every model.

- Owner's decisions: channel managers are the main users (the analytics team sets up once); clear data errors will
  be fixed automatically with a log and an undo; stop adding analyst-facing checks.
- Built the "What to do" page (now the app's first page): one plain answer per channel, at most 3 actions, and
  "Show the analysis" for the analytics team. Demo: Search_NonBrand "room to grow" (truly $1.33 back per extra $1),
  the other six "keep as is": cautious, never the wrong direction.

- Owner opened the app: clear. Changes from the feedback: coloured signals with words instead of "amber", a plain
  explanation of why no model is "best", and a response-curve tab. Halo stays a known limit (Phase 2).
- One-button refresh (`python -m src.refresh`): fixes identical duplicates automatically (logged, can be undone),
  holds back new data when unclear issues wait, runs only the models that are out of date, then the trust check
  and advice. Demo: 75 seconds. The app shows when it last ran and whether issues wait.
- Bug fixed: the change log's lift-test rows (since 29 November) were shifted by one column; the log now has fixed
  columns and old files are repaired.

**Next**
- Budget planner (roadmap 6), using the response curves and guardrails.
- Later: a refresh button inside the app (local only), README and deployment.

## 2026-12-14: longer Model 3 runs, tested on 39 real brands not used before

**Done**
- Added a `long` setting for Model 3 (twice the draws, the same reliability checks) and a `--fresh` option to the
  real-brand test. Wrote the plan and pass marks and put them on GitHub before running anything.
- Ran Models 1–3 (and the long Model 3) on 39 real brands not used before: 390 runs, no crashes, about 80 minutes.

**Decisions**
- Fresh brands chosen by a rule (at least 18 months of history, revenue above 1,000 a day, at least 2 main channels),
  never by results.
- Whether the long run becomes the setting for real clients: waiting for the owner.

**Findings** (details: `docs/benchmarks/2026-12-14-conjura-long-results.md`)
- Long run: passes its checks for 36 of 39 brands (normal run 29), fixes every near miss, same answers.
- On these smaller brands no model beats a simple average for 70% of brands (weekly errors about 30–40%).
- Model 3's ranges are wide here: passing the checks partly means the data taught little.

- Verdict discussed with the owner: the pipeline, comparison and honesty work; the ROIs are not proven on real data
  (only a lift test can do that). The honest pitch: "TrueMix compares several models, shows which numbers can be
  trusted, and says which test to run where they can't", not "TrueMix tells you your true ROI".

**Next**
- Owner: make the long run the default for real clients?
- Owner: choose the order. Recommended: (1) the "can we trust this?" check (roadmap 3e), including a warning for
  small or noisy businesses; (2) the Measurement page; (3) Meridian (Model 4). Meridian first is also possible.

## 2026-12-13 (evening): Heusch benchmark run and not passed

**Done**
- Checked whether the repository could go public: no secrets or personal emails in its history, but not ready
  as a showcase (no README or license, personal notes visible, one working app page, no outside validation).
- Built the benchmark (`src/benchmark_heusch.py`): the published file plus 10 new versions, because the
  published one reuses the same random numbers for shopping-ad spend and product quality.
- Added weekly data for every model and 8 weeks of carry-over for TV; fixed the "(prior only)" row being lost
  when Model 3 retries. Demo results unchanged apart from sampling noise in the uncalibrated Model 3.

**Decisions**
- Public-repository clean-up waits until we're ready to publish (owner).
- Overriding goal (owner): users upload their files and the tool takes care of the rest; questions are optional.
- Roadmap additions: promotion gaps, "can we trust this?" check, input versions A/B/C, marketing calendar import.

**Findings** (details: `docs/benchmarks/2026-12-13-heusch-results.md`)
- Model 3 passed our reliability checks in 1 of 10 versions without a lift test and 0 of 10 with one.
- No model's average ROIs beat the starting assumptions alone.
- For diagnosis only: one lift test corrected shopping ads (13.9 → 4.0, truth 4.2) but Meta got worse
  (1.2 → 9.0, truth 2.9). Better promotion data helped every model.

- Switch-off tests (`docs/benchmarks/2026-12-13-switch-off-results.md`): no single data problem explains the failure.
  Perfect promotions help Model 1 but don't fix it; only the lift test brought shopping ads near the truth throughout.
- Model 2 could build an answer from a handful of usable settings without warning; it now refuses below 10.
- Real brands: ad spend and sales usually move together (median weekly correlation 0.73 across 142 series).

- Real brands (24 from Conjura, `docs/benchmarks/2026-12-13-conjura-results.md`): not passed, but encouraging. All models
  predict better than a simple average; Model 3 crashed on paused or new channels (fixed) and then passed its checks
  on 7 of 24 brands; Models 1–2's ROIs move too much when 26 weeks are removed.

**Next**
- Longer Model 3 runs (most refusals are near misses), judged on real brands not used yet.
- "Can we trust this?" check and lift-test advice before the calendar import.
- Owner to decide: may TrueMix fix clear errors by itself (with a log and undo)?

---

## 2026-12-12 and 12-13: Model 3 (PyMC-Marketing) built, validated and honestly reviewed

**Done**
- Installed PyMC-Marketing 1.5.0 (dry run first: no existing library changed) and the **nutpie** sampler
  (fast without a C++ compiler); both in `requirements-models.txt` only.
- Checked the library's real behaviour before coding (normalised carry-over, Hill curve, lift tests in
  real dollars as one signed row).
- Wrote **Model 3** (`src/measurement/pymc_mmm.py`): weekly data, frozen priors converted to the model's
  units, curve shapes by channel type, LT-001 as one calibration row, strict convergence rules, results
  through the same tables as Models 1–2, posteriors kept on the PC only.
- **Prior checks caught two too-loose assumptions before any fit** (simulated revenue from −3× to 5.5×
  the best week); tightened with the owner's approval and written reasons.
- **Found and fixed a silent bug:** PyMC-Marketing 1.5 ignored our sampler settings, so early runs used
  its defaults. Caught because different settings gave identical numbers; a test now guards it.
- Statistician's **post-results review** applied: next-dollar ROI over the right weeks, promotion and
  carry-over settings read from the profile, checks on derived ROIs, a "(prior only)" row in the answer
  key, precise lift-test wording, prior-vs-data conflict warnings.
- Answered: how the owner validates statistics without being a statistician; GitHub (stores code) vs
  Streamlit (runs the app); space on GitHub (1.3 MB used of ~1 GB).

**Decisions**
- Real-data checks (Heusch benchmark, Conjura brands) move **before** Model 4.
- The demo data is not changed for better-looking results; a second scenario (e.g. halo) may be added later.
- A human MMM practitioner review before going public is a firm step.
- Controls Normal(0, 0.2) and noise HalfNormal(0.2) (after the prior check); concavity check =
  "concave where spend happens".

**Findings**
- Model 3 meets every frozen target: hidden-weeks error 1.6% (Models 1–2: 1.8% / 1.9%); Search_Brand
  2.96 vs a true 3.0 (Models 1–2: about 0.5); average-ROI error 0.19 (Model 1: 0.74); truth inside the
  range 7 of 7 / 6 of 7; revenue split 43 / 5 / 52% vs a true 45 / 5 / 50%.
- Honest qualifiers: the priors alone also cover 7 of 7 (the error is what shows learning: 0.80 → 0.19);
  much of the gain depends on the curve-shape rule, which resembles our generator; **next-dollar ROI is
  not solved** (error 0.41 vs Model 1's 0.37, ranking no better than chance); Retargeting over-credited,
  and the independent LT-002 test flags it (2.4 test SEs too high).

**Next**
- Heusch benchmark (about 1–2 hours): download, weekly adapter (has TV), run Models 1–3, score against its truth.
- Then one or more real Conjura brands (the owner downloads the file from Figshare by hand).

---

## 2026-11-30: dashboard, GitHub, the TrueMix name, and everything Model 3 needs

**Done**
- **Dashboard (`streamlit run app.py`)**, iPhone-like look in light and dark mode. Data health page
  (quality scorecard, spend and revenue trends, date coverage, raw vs after-fixes switch) plus
  placeholder pages for Performance, Measurement, Budget planner and AI Copilot.
- **GitHub set up** (private), with the GitHub noreply email on every version (the Gmail address was
  removed from all history before the first upload). Real client folders can never be uploaded.
- **Renamed the tool to TrueMix** (the local folder keeps its old name so the Python environment works).
- **Code review fixes (2026-11-29 review):** fingerprint identical on Windows and Linux; blank numbers
  flagged instead of becoming $0; no more approval deadlock; requirements split into app / dev / models
  (the old file couldn't install on Linux); all ranges 90% and labelled; one friendly error type
  (`UserError`); lift-test type and spend change, with "TrueMix suggests, you confirm"; a daily revenue
  split for every model; lift tests compared over the same weeks; next-dollar ROI that works for any model.
- **Three AI expert reviewers:** data engineer, statistician, seasoned marketer (`.claude/agents/`).
- **Statistician reviewed the Model 3 design;** all its "must" items done: weekly converter (part-weeks
  dropped), one calibration row per lift test, every model scored on the same full hidden weeks,
  curves stored per day.
- **Model 3's priors, success targets and run rules written and frozen before any result** (version
  `249cbd4` on GitHub proves the timing).

**Decisions**
- Model 3 = standard PyMC-Marketing first (weekly × campaign), custom multiplicative "Model 3b" later.
- Curve shapes by channel type: concave for search, shopping, retargeting; S-shapes allowed for video,
  awareness, prospecting.
- Calibrate on LT-001 (Search_Brand) only; keep LT-002 (Retargeting) as an independent check.
- Run Model 3 with and without the lift test, plus a neutral-shape check run.
- Brand health module added to Phase 2 (branded search from Google Trends in the MVP's external-data step).
- Campaign grouping will be an editable table (not drag-and-drop).

**Findings**
- Daily revenue split (demo): both models get promotions right (4.8% vs a true 5.1%) but give about
  15 points of the ads' credit to the baseline (61–64% vs a true 45%): that's why their ROIs are low.
- Fair accuracy: on the same 12 full hidden weeks, Model 1 = 1.8%, Model 2 = 1.9% error.
- With fair 90% ranges, Model 1's next-dollar ranges contain the truth for 3 of 7 campaigns (5 of 7 at 95%).
- Statistician's expectation: Model 3's gain will come mostly from the lift test, not from being
  Bayesian; Retargeting will probably read "too high" against LT-002.

**Next**
- Install PyMC-Marketing (into `requirements-models.txt` only), then build Model 3: quick run → prior
  checks → full runs (with and without LT-001) → results and comparison.

---

## 2026-11-29: fairer comparisons, lift tests, model window, first charts

**Done**
- Pinned library versions; fixed a crash when a platform renames a column.
- Data fingerprint on every result, so the comparison never mixes old and new data.
- Tested the reviewer's "interaction controls" idea; declined it with numbers (helped one model,
  hurt the other and the hidden-period accuracy).
- **Next-dollar (marginal) ROI** next to average ROI; honest comparison labels (agree / weak evidence /
  pays back from whole ranges).
- **Lift tests** accepted as an input; two planted in the demo (Search_Brand, Retargeting).
- Each client can choose the **modelling window** (start/end dates).
- **Visual check page** (`python -m src.visuals.report`): fit, ROI ranges vs truth and lift tests,
  response curves vs the true curves, revenue split.
- Hosting plan decided (portfolio demo on free Streamlit; heavy models trained locally or in Colab).

**Findings**
- Marginal ROI is not recovered better in % terms; neither model ranks campaigns by where the next
  dollar works best (rank match 0.14 and −0.43).
- Search_Brand: true ROI 3.0, both models about 0.5, and they "agree": agreement ≠ truth. The lift
  test measured 3.44.

---

## 2026-11-28: realistic demo data, promotions, first tests

**Done**
- Studied public e-commerce MMM data (the Conjura dataset of ~100 brands) and rebuilt the demo
  generator to match real patterns: budgets that move together, a different true curve per campaign,
  promotions, growth, pauses, fewer budget tests.
- Promotions flow from their own export into the models as a control.
- Shared helpers for all models; `target` required in every results table; first automatic tests.
- Second code review.

**Findings**
- On realistic data, a sharper search for Model 2's settings made it worse (it fits noise): the data
  alone can't pin down the curves. Lift tests are the real fix.

---

## 2026-11-27: architecture and the first two models

**Done**
- Four-module architecture (Data Ops, Measurement, Forecasting & Optimization, AI Copilot) that talk
  only through standard tables; shared contracts in `src/core/`.
- Data Ops refresh pipeline; e-commerce business profile (targets, holidays).
- **Model 1** (regression baseline) and **Model 2** (Robyn-style ridge), plus the model comparison.
- First code review (senior-reviewer agent).

**Findings**
- Good fit ≠ correct ROI: both models predicted hidden days well but missed the true ROIs.

---

## 2026-11-25: project start

**Done**
- Setup (Python, VS Code, project environment, git).
- Synthetic data generator with each platform's real export format and 5 planted data problems.
- Data loader (platform detection, column mapping), data-quality checks (pass/warn/fail), and
  fix suggestions with human approval and a change log; per-client folders.
