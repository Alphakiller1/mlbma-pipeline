# Weather and tempo publication — 2026-12-04

## Venue conditions

`/api/game-weather` refreshes the shared homepage, NFL/CFB/NBA/CBB cards and
matchup headers after the published slate renders. ESPN supplies fixture IDs,
start times, venue and indoor status. Outdoor forecasts at known NFL venues
use Open-Meteo's hourly temperature, WMO condition, wind, gust and precipitation
probability in Fahrenheit and mph, matched to the kickoff hour in UTC. Other
outdoor venues use ESPN/AccuWeather's game-time forecast when available.

The endpoint accepts up to eight validated dates. Requests are batched by UTC
date and cached for five minutes; upstream hourly forecasts cache for fifteen
minutes. An outage keeps the published slate usable. Past finals never receive
today's forecast. Missing conditions remain unpublished. Indoor basketball and
fixed domes show indoor status. Retractable roofs remain unconfirmed and their
outdoor forecast is labeled accordingly. Both numeric zero and zero percent
are valid readings. Matchup headers show the source and check time.

Venue and home-city coordinates reuse the existing Python registries. Tests
keep the Worker copies synchronized. Neutral CFB travel is measured from each
school's home city to the verified venue; it cannot assume the nominal home
school stays at home. Unknown coordinates leave travel unmeasured. Rest uses
the latest completed game on ESPN's team schedule, rather than a retained
statistical log that may stop a week earlier.

## CBB projected game tempo

`pipeline/cbb_public/tempo_projection.py` resolves each finished D-I game once
from the published game logs. It does not use full-season opponent averages
as pregame features. Every evaluation date is predicted using strictly earlier
dates, with at least three prior games per team. Four regularized opponent-
adjusted candidates, with or without recent weighting, are selected on earlier
evaluation dates and tested on a later period against the additive baseline.
The selected candidate publishes only after a held-out improvement.

The December 4 snapshot contains 1,376 unique training games, 435 tuning
forecasts and 322 held-out forecasts from November 25–December 3. Opponent
adjustment without extra recent weighting earned MAE **3.766** possessions per
40 against **4.116** for the additive baseline, an **8.5%** reduction in this
sample. This is early-season validation, not a guarantee for future matchups.
The displayed 80% game range uses the held-out absolute-error quantile, not a
confidence interval on the mean. Thin team samples remain labeled.

The daily exporter uses numeric team IDs. Retained files use text IDs.
The forecast compares both as text before matching a logged opponent, so both
publication paths validate the same set of games. The December 21 rebuild
used 2,066 games through December 19. The selected method averaged 3.488
possessions per 40 of absolute error over 496 held-out games, compared with
3.825 for the additive baseline.

The model is rebuilt by the normal factual exporter and after publication
merges retain older team contexts. Its summary lives in the same-season tempo
baseline. Forecasts are withheld for completed games, target dates already in
the training data, under-three-game teams and samples more than seven days old.
No score, win probability or betting recommendation is introduced.

Seconds and possessions use the existing fastest-first rank pool and the shared
snail/lightning icons. The opponent-response coefficient is ranked separately;
it is not a speed measure and does not receive speed icons.

## CFB schedule context

When the current-week feed has no SP+/FPI schedule breakdown, the schedule panel
uses the available opponent-adjusted schedule record and identifies its through
week and inclusion of FCS opponents. The next opponent's published SP+ is a
separate table for this matchup. Older remaining schedules are never relabeled
as current. Neutral-site games with no valid X Factor are explicitly unscored
and show measured travel/rest. The fitted home/away score is never extrapolated
to a neutral championship or replaced with a fabricated zero.
