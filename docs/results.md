# Results: how well can we predict outage length?

Tested Dec 23, 2026. Every number here is printed by `python -m src.model` (when an outage starts) or
`python -m src.checkin_model` (once the power is out).

## In short

We have two models. One answers "how long might it last?" as an outage starts. The other is a **storm
check-in**: once the power is out, it uses how many customers are out in the county and the state.

- **Knowing how many homes are out matters most.** Six hours into an outage that lasted over a day, the
  check-in missed the time left by 29 hours on average. The county's usual length missed by 43, and the same
  model without the customer counts by 40.
- **When an outage starts, the model beats the county's usual length, but only by a little.** Its average miss is
  8.2 hours, against 9.5.
- **Long outages are still hard at the start.** 52% of outages over 24 hours lasted **longer than the high number**.
- **Week-long outages are still too low, even with the check-in.** One day into the March 2025 ice storm it said
  3 to 9 more days for Cheboygan. It was really 22.6.

**What this means for the app:** the high number is not a safe upper limit. If a backup outlasts
the high number, that must never be shown as "you are safe to stay home".

## What changed on Dec 23

| | Before | Now |
| --- | --- | --- |
| Outage data | No 2023, and 2022 stopped on November 12 | Every month from November 2014 to 2025 |
| Weather | Open-Meteo's archive, which changes source in 2017 | One source, ERA5, for every year |
| Model at the start | Trained on 26,824 outages, average miss 8.3 h (50.0 h over 24 h) | Trained on 31,378, average miss 8.2 h (48.5 h over 24 h) |
| Once the power is out | Weather only, hardly better than the county's usual | Uses customers out: 20 to 34% smaller average miss than the county's usual, all outages |
| Outages over a week to learn from | 18, in five states | 554 for the check-in, in 48 states and DC |

The test outages are the same 8,307 as before.

## What we did

- **Data:** 43,631 major outages in Michigan, Ohio, Indiana, Wisconsin and Illinois. The check-in also learns from
  the rest of the lower 48 states and Washington, DC: 223,593 outages in all.
- **Train:** 2014 to 2022. **Adjust the range:** 2023, five states. **Test:** 8,307 outages from 2024 and 2025
  in the five states, of which 909 lasted over 24 hours and 18 over a week.
- **What the starting model sees:** county, number of customers, month, weekday, hour, the weather in the 12
  hours before and after the start, and the county's usual outage length in the training years.
- **What the check-in also sees:** hours since the outage began, the share of the county's customers out now, and
  the share of the state's customers out. Weather is for the 12 hours before and after the check-in. A family
  can look both counts up on an outage map.
- **What neither sees:** `peak_customers_out`, because nobody knows the peak during an outage, or
  anything about when the outage ended. The code refuses these columns.
- **Low, middle and high:** about 10% of outages should end before the low number, half before the
  middle, and about 10% should outlast the high number. On 2023 the high numbers were too low, so they were raised.
- **The comparison:** the county's own low, middle and high from 2014 to 2022, with the same
  2023 adjustment. Counties with under 10 past outages use their state's figures.
- **What was chosen how:** settings were picked using 2014 to 2022. Which inputs to use was picked by trying them on
  2020 to 2023. The test years were scored once, after that, and not used to choose anything.

How to read the tables: *typical miss* is the middle one when all misses are lined up (the
median). *Average miss* is pulled up by the very long outages. Both measure the middle number.

## When the outage starts: full length

| Outages | Method | Typical miss | Average miss | Inside range | Shorter than low | Longer than high |
| --- | --- | --- | --- | --- | --- | --- |
| All (8,307) | **Model** | 2.1 h | 8.2 h | 81% | 11% | 8% |
| All (8,307) | County's usual | 2.5 h | 9.5 h | 84% | 8% | 7% |
| Over 24 h (909) | **Model** | 30.8 h | 48.5 h | 48% | 0% | 52% |
| Over 24 h (909) | County's usual | 37.5 h | 56.0 h | 46% | 0% | 54% |

- The model's average miss is smaller by 1.3 hours for all outages (95% interval 1.0 to 1.6), and
  by 7.5 hours for those over 24 hours (5.7 to 9.3).
- Its range is also narrower: typically 14 hours wide, against 30.
- For outages over 24 hours, the middle number was too short 97% of the time. Most outages are
  short, and at the start a long one often looks like the rest.
- As a warning sign, a high number over 24 hours caught 86% of the outages that did last over 24
  hours. It was right 29% of the time. The county's usual length caught 81%, but only by warning about 62% of
  all outages, and was right 14% of the time. The model warned about 32%.

## When the outage starts: hours until 90% of power is back

This is `hours_to_90`: when customers out falls to 10% of the peak.

| Outages | Method | Typical miss | Average miss | Inside range | Shorter than low | Longer than high |
| --- | --- | --- | --- | --- | --- | --- |
| All (8,307) | **Model** | 1.6 h | 5.6 h | 80% | 11% | 10% |
| All (8,307) | County's usual | 1.9 h | 6.3 h | 84% | 9% | 8% |
| Over 24 h (909) | **Model** | 19.3 h | 31.3 h | 50% | 1% | 49% |
| Over 24 h (909) | County's usual | 23.3 h | 35.1 h | 48% | 0% | 52% |

"Over 24 h" always means the full outage lasted over 24 hours.

## Storm check-in: hours left once the power is out

*No counts* is the same model without the two customer counts, to show what they add. A moment is only scored
if the county had a reading in the 15 minutes before it, since otherwise nobody could have looked the number up.

**Average miss, in hours:**

| Already out | Outages | **Check-in** | No counts | County's usual | Smaller than usual by (95% interval) |
| --- | --- | --- | --- | --- | --- |
| 1 h | All (6,122) | **8.8** | 9.9 | 11.6 | 2.8 (2.1 to 3.5) |
| 1 h | Over 24 h (900) | **38.6** | 45.9 | 54.1 | 15.6 (13.1 to 17.5) |
| 3 h | All (4,080) | **10.5** | 12.9 | 15.1 | 4.5 (3.4 to 5.7) |
| 3 h | Over 24 h (903) | **32.7** | 43.2 | 49.0 | 16.3 (12.5 to 19.3) |
| 6 h | All (2,756) | **12.7** | 16.4 | 18.4 | 5.7 (4.2 to 7.2) |
| 6 h | Over 24 h (909) | **29.1** | 40.0 | 42.8 | 13.7 (10.1 to 17.0) |
| 12 h | All (1,744) | **14.9** | 21.2 | 22.1 | 7.3 (5.1 to 9.5) |
| 12 h | Over 24 h (909) | **24.7** | 35.5 | 35.4 | 10.7 (7.0 to 14.4) |
| 24 h | All are over 24 h (903) | **20.3** | 29.3 | 30.6 | 10.3 (6.6 to 14.6) |
| 48 h | All are over 24 h (357) | **34.8** | 44.1 | 44.9 | 10.1 (4.2 to 17.4) |

**The range and the warning.** The warning here means the high number puts the whole outage over 24 hours.

| Already out | Inside range | Inside range, over 24 h | Typical width (county's usual) | Long outages warned | Warnings right (county's usual) |
| --- | --- | --- | --- | --- | --- |
| 1 h | 81% | 66% | 15 h (39 h) | 91% | 36% (15%) |
| 3 h | 82% | 74% | 20 h (53 h) | 96% | 41% (22%) |
| 6 h | 85% | 82% | 26 h (69 h) | 98% | 46% (33%) |
| 12 h | 82% | 84% | 31 h (81 h) | nearly all | 54% (52%) |
| 24 h | 78% | 78% | 36 h (90 h) | | |
| 48 h | 75% | 75% | 42 h (93 h) | | |

At 48 hours the range is a little too narrow: 18% of outages lasted longer than the high number, instead of the 10%
we aimed for.

## The March 2025 ice storm in northern Michigan

Neither model was trained or adjusted on this storm.

**At the start, full length:**

| County | Low | Middle | High | What happened | County's usual (low, middle, high) |
| --- | --- | --- | --- | --- | --- |
| Cheboygan | 3 h | 42 h | 117 h (4.9 days) | 566 h (23.6 days) | 1, 7, 66 h |
| Otsego | 3 h | 39 h | 114 h (4.8 days) | 448 h (18.7 days) | 1, 4, 72 h |
| Montmorency | 3 h | 25 h | 97 h (4.0 days) | 512 h (21.3 days) | 1, 3, 55 h |

**Storm check-in, hours left (low / middle / high):**

| County | After 6 h | Really left | After 12 h | Really left | After 24 h | Really left |
| --- | --- | --- | --- | --- | --- | --- |
| Cheboygan | 5 / 27 / 85 | 560 | 12 / 55 / 112 | 554 | 65 / 143 / 216 | 542 |
| Otsego | 9 / 71 / 132 | 442 | 14 / 90 / 161 | 436 | 59 / 138 / 247 | 424 |
| Montmorency | 6 / 48 / 166 | 506 | 7 / 58 / 189 | 500 | 49 / 154 / 343 | 488 |

- **After one day it says days, and picks out the worst places.** Of the 49 Michigan counties still out then, the
  12 with the longest middle numbers were exactly the 12 that were out for over a week. This is one storm, so it
  is an example, not proof.
- **It is still far too low.** For Cheboygan after a day, even the high number (9 days) was less than half of the
  22.6 days that were left.
- **It is not steady early on.** For Cheboygan the high number fell from 150 hours at the start to 75 two hours in,
  because only 4% of customers were out by then. The county had not yet been hit hard.

## Would a pre-trained model do better?

We tried [TabICL v2](https://github.com/soda-inria/tabicl) (BSD license), a model pre-trained to work on tables. We used
300 check-ins 6 hours in, from 2022 and 2023. Given the same 3,000 outages to learn from, it did no
better than our kind of model (average miss 13.8 hours against 13.7). Ours trained on all the outages did
best (13.0). TabICL also needs PyTorch, which is too heavy for our free web server. This was a small,
rough comparison, on years before the test.

## Limits

- **The test used real weather for the 12 hours after each moment.** Live, that would be a forecast,
  which can be wrong. For the starting model with only the weather *before*, the average miss is 8.5 hours for
  all outages and 50.4 for those over 24 hours: a bit worse, but still better than the county's usual (9.5 and 56.0).
- **The check-in was tested with EAGLE-I's own counts.** Someone reading a power company's map may see slightly
  different numbers, or not know exactly when the county's outage began.
- **It only knows about outages that became major** (5% of customers, or 1,000, out at the peak).
  When an outage starts, nobody knows yet whether it will. Small outages were not
  tested, so live results may differ.
- **It does not see damage**, such as lines down or crews available.
- **Tested in five Midwest states only.**
- Weather comes from one point per county (see `docs/data-notes.md`, #9).

## What the website shows

- **"If the power went out now"** runs the starting model on today's weather forecast.
- **"The power is out now"** runs the check-in on today's forecast and the three numbers someone types in.
- None of the results here measure live use: every test above used weather records, not forecasts.

The map and the storm replay cover March 28 to 31, 2025, labeled as a past storm and not a live
forecast (`python -m src.storm_replay`). They show the prediction made at the start of each county's
longest major outage in those days, next to how long the power was really out. Counties still out a day later also show
what the check-in would have said then. Most southern counties lost power a day or two after the north, with no ice in their
weather data.

- **At the start, the power was out longer than the high number in 45 of the 57 counties.** Another 11 ended
  inside the range, and one ended before the low number.
- **The "could last many days" warning (high number over 24 hours) reached all 12 counties that were
  out for over a week.** But 50 of the 57 counties got it, so it did not show which would be out longest.
- The highest number for any county was 117 hours. Twelve counties were out for over 400 hours.
- **A day in, 26 of the 49 counties still out ended inside the check-in's range.** The other 19 lasted longer than its high
  number and 4 ended before its low number.
- Picking each county's *longest* outage uses hindsight, and makes the model look worse than picking
  a random one would. It is the outage families there would remember.
