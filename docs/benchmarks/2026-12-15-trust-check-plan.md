# "Can we trust this?" check, step 1 (data only): rules and limits (written before running it on any data, 2026-12-15)

**What it is:** before any model runs, TrueMix looks at the data and gives each channel a light (green / amber / red) and a plain reason,
plus a few lights for the business as a whole. Nothing is fixed or ignored: a light only travels with the results as a warning,
with a suggestion of what would help. Roadmap 3e. Later steps add checks after the models (did the data teach the model anything,
do the models agree, which sales jumps nobody explains) and a ranked "what would help most" list.

All checks use full Monday-Sunday weeks in the modelling window (the same weeks Model 3 uses). Limits are rules of thumb, chosen now,
before seeing how they label any data. Changing a limit after seeing results needs a written reason in this file.

## Channel checks
| Check | Measures | Amber | Red | Why it matters |
|---|---|---|---|---|
| Size | channel's share of all ad spend | under 3% | - | small effects drown in normal ups and downs |
| Spend variation | weekly spend's standard deviation / its average | under 0.30 | under 0.15 | steady spend can't show what each dollar does |
| Weeks with spend | weeks with any spend | under 26 | - | too few weeks to learn from |
| Moves with another channel | highest correlation of weekly spend with any other channel | 0.80 or more | 0.90 or more | the models can't split credit between the two |
| Follows sales | correlation of weekly spend with weekly sales | 0.90 or more | - | budgets may follow sales instead of causing them (not red: ads that work also look like this) |
| Sale-week push | average spend in promotion weeks / other weeks (only if a promotions file exists) | 1.5 or more | - | the results lean on the promotions file being complete |

## Business checks
| Check | Measures | Amber | Red |
|---|---|---|---|
| History | full weeks | under 78 | under 52 |
| Sales noise | median distance of weekly sales from the median of the 5 weeks around it | over 10% | over 20% |
| Ads vs sales | all ad spend / sales | under 5% | - |
| Promotions | is a promotions file provided? | no | - |
| Lift tests | any lift test measured on this target? | no | - |

A channel's light is the worst of its own checks. Business lights are shown separately and apply to every channel.

## How we'll judge it (expectations written now)
Run on the demo, the Heusch versions and the 63 real brands. No answer key says which channel "should" be red, so these are sense checks:
1. **Heusch steady-spend versions** get more amber or red on spend variation than the same versions with normal spend.
2. **The 39 smaller real brands** get more business ambers or reds (noise, ads vs sales) than the first 24.
3. **Where Model 3's data taught it little** (its range at least 70% as wide as the assumption's), channels are more often amber or red than
   where it learned a lot. If not, the check doesn't spot what matters, and we say so.
4. **The demo:** Search_Brand is the campaign the models got most wrong. We report its light as it comes out; the check is not tuned to catch it.

No limit is changed to make these come out better.

## Change after the first run (2026-12-15, owner approved)
**Sale week redefined.** Before: any week with a discount above 0. After: a week whose average discount is at least 5 percentage points
above the brand's median week. Reason: a definition error, not a limit tuned for a better score. The real brands' promotion input is an
average discount that is above 0 almost every day, so "sale weeks" were nearly all weeks and the rule fired for 58-67% of channels,
which would teach users to ignore warnings. The limit (1.5x more spend in sale weeks) is unchanged. Before and after numbers are in the results.
