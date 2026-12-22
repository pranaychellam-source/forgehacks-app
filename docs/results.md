# Results: how well can we predict outage length?

Tested Dec 22, 2026. Every number here is printed by `python -m src.model`.

## In short

- **The model beats a county's usual outage length when an outage starts**, on outages it had
  never seen. Its average miss is 8.3 hours, against 9.5 for the county's usual length.
- **Its range is about right overall, but not for long outages.** 80% of all outages ended inside
  the range. For outages over 24 hours, only 42% did, and the other 58% lasted **longer than the high number**.
- **Once an outage has lasted 12 or 24 hours, the model is hardly better than the county's usual
  length.** For long outages the difference is too small to call.
- **It missed the March 2025 ice storm badly.** In the three counties below, its highest guess
  at the start was about 3 to 4 days. The power was out for 19 to 24 days.

**What this means for the app:** the high number is not a safe upper limit. If a backup outlasts
the high number, that must never be shown as "you are safe to stay home".

## What we did

- **Data:** 39,162 major outages in Michigan, Ohio, Indiana, Wisconsin and Illinois that have weather.
- **Train:** 26,824 outages from 2014 to 2021. **Adjust the range:** 4,031 from 2022.
  **Test:** 8,307 from 2024 and 2025, of which 909 lasted over 24 hours. We have no 2023 data.
- **What the model sees:** county, number of customers, month, weekday, hour, the weather in the 12
  hours before and after the start, and the county's usual outage length in the training years.
- **What it never sees:** `peak_customers_out`, because nobody knows the peak during an outage, or
  anything about when the outage ended. The code refuses these columns.
- **Low, middle and high:** about 10% of outages should end before the low number, half before the
  middle, and about 10% should outlast the high number. On 2022 the high number was too low, so it was raised by
  about 23%. The low number barely moved.
- **The comparison:** the county's own low, middle and high from 2014 to 2021, with the same
  2022 adjustment. Counties with under 10 past outages use their state's figures.
- **Settings** were chosen by training on 2014 to 2019 and checking on 2020 and 2021. The test
  years were not used to choose anything.

How to read the tables: *typical miss* is the middle one when all misses are lined up (the
median). *Average miss* is pulled up by the very long outages. Both measure the middle number.

## When the outage starts: full length

| Outages | Method | Typical miss | Average miss | Inside range | Shorter than low | Longer than high |
| --- | --- | --- | --- | --- | --- | --- |
| All (8,307) | **Model** | 2.1 h | 8.3 h | 80% | 11% | 10% |
| All (8,307) | County's usual | 2.5 h | 9.5 h | 82% | 9% | 10% |
| Over 24 h (909) | **Model** | 31.1 h | 50.0 h | 42% | 0% | 58% |
| Over 24 h (909) | County's usual | 37.5 h | 56.0 h | 36% | 0% | 64% |

- The model's average miss is smaller by 1.2 hours for all outages (95% interval 0.9 to 1.4), and
  by 6.1 hours for those over 24 hours (4.5 to 7.6).
- Its range is also narrower: typically 13 hours wide, against 24.
- For outages over 24 hours, the middle number was too short 98% of the time. Most outages are
  short, and at the start a long one often looks like the rest.
- As a warning sign, a high number over 24 hours caught 82% of the outages that did last over 24
  hours. It was right 31% of the time. The county's usual length caught 69% and was right 15% of the time.

## When the outage starts: hours until 90% of power is back

This is `hours_to_90`: when customers out falls to 10% of the peak.

| Outages | Method | Typical miss | Average miss | Inside range | Shorter than low | Longer than high |
| --- | --- | --- | --- | --- | --- | --- |
| All (8,307) | **Model** | 1.6 h | 5.6 h | 80% | 10% | 10% |
| All (8,307) | County's usual | 1.9 h | 6.3 h | 82% | 9% | 10% |
| Over 24 h (909) | **Model** | 19.5 h | 31.7 h | 45% | 1% | 54% |
| Over 24 h (909) | County's usual | 23.3 h | 35.2 h | 41% | 0% | 59% |

"Over 24 h" always means the full outage lasted over 24 hours. The average miss is smaller by 0.7
hours for all outages (0.5 to 0.8) and by 3.5 hours for the long ones (2.8 to 4.2).

## Hours left when power has already been out for 6, 12 or 24 hours

These are separate models, trained only on outages that got that far. The comparison is the
county's usual hours left at the same point. They predict the end of the full outage only: during
an outage nobody knows the peak, so nobody knows whether 90% is back.

| Already out | Outages | Method | Typical miss | Average miss | Inside range | Longer than high |
| --- | --- | --- | --- | --- | --- | --- |
| 6 h | All (2,779) | **Model** | 5.9 h | 16.8 h | 81% | 12% |
| 6 h | All (2,779) | County's usual | 7.5 h | 18.3 h | 80% | 11% |
| 6 h | Over 24 h (909) | **Model** | 23.0 h | 41.4 h | 63% | 37% |
| 6 h | Over 24 h (909) | County's usual | 25.6 h | 43.1 h | 67% | 33% |
| 12 h | All (1,756) | **Model** | 7.4 h | 21.4 h | 79% | 12% |
| 12 h | All (1,756) | County's usual | 8.8 h | 22.0 h | 77% | 13% |
| 12 h | Over 24 h (909) | **Model** | 18.1 h | 36.0 h | 76% | 24% |
| 12 h | Over 24 h (909) | County's usual | 17.5 h | 35.7 h | 76% | 24% |
| 24 h | All are over 24 h (909) | **Model** | 11.5 h | 30.2 h | 72% | 16% |
| 24 h | All are over 24 h (909) | County's usual | 12.3 h | 30.4 h | 72% | 14% |

How much smaller the model's average miss is, with 95% intervals:

| Already out | All outages | Over 24 h |
| --- | --- | --- |
| 6 h | 1.6 h (1.1 to 2.0) | 1.6 h (0.4 to 3.0) |
| 12 h | 0.6 h (0.1 to 1.2) | −0.3 h (−1.4 to 0.7): no real difference |
| 24 h | 0.2 h (−0.6 to 1.1): no real difference | same outages |

At 24 hours the range is too narrow: it held 72% of outages instead of the 80% we aimed for.

## The March 2025 ice storm in northern Michigan

What the model would have said. The storm was not in the training or adjustment data.

**At the start, full length:**

| County | Low | Middle | High | What happened | County's usual (low, middle, high) |
| --- | --- | --- | --- | --- | --- |
| Cheboygan | 3 h | 15 h | 91 h (3.8 days) | 566 h (23.6 days) | 1, 6, 51 h |
| Otsego | 3 h | 20 h | 84 h (3.5 days) | 448 h (18.7 days) | 1, 4, 62 h |
| Montmorency | 2 h | 16 h | 80 h (3.3 days) | 512 h (21.3 days) | 1, 3, 36 h |

**At the start, hours until 90% was back:**

| County | Low | Middle | High | What happened |
| --- | --- | --- | --- | --- |
| Cheboygan | 2 h | 11 h | 51 h | 375 h (15.6 days) |
| Otsego | 2 h | 10 h | 50 h | 375 h (15.6 days) |
| Montmorency | 1 h | 8 h | 42 h | 444 h (18.5 days) |

**Hours left, later in the storm (low / middle / high):**

| County | After 6 h | Really left | After 12 h | Really left | After 24 h | Really left |
| --- | --- | --- | --- | --- | --- | --- |
| Cheboygan | 5 / 29 / 86 | 560 | 4 / 19 / 95 | 554 | 7 / 28 / 84 | 542 |
| Otsego | 3 / 17 / 101 | 442 | 6 / 26 / 100 | 436 | 10 / 26 / 79 | 424 |
| Montmorency | 4 / 14 / 73 | 506 | 5 / 23 / 81 | 500 | 6 / 20 / 63 | 488 |

The model saw that this was worse than usual: its middle numbers at the start are about 2.5 to 6 times each county's
usual. But it was still far too low, and it did not catch up as the storm went on. Outages this
long are very rare in the training years, and this kind of model cannot predict beyond what it
has seen often. A family relying on the high number would have planned for under 4 days.

## Limits

- **The test used real weather for the 12 hours after the start.** Live, that would be a forecast,
  which can be wrong. With only the weather *before* the start, the average miss is 8.6 hours for
  all outages and 51.3 for those over 24 hours: a bit worse, but still better than the county's usual (9.5 and 56.0).
- **It only knows about outages that became major** (5% of customers, or 1,000, out at the peak).
  When an outage starts, nobody knows yet whether it will. Small outages were not
  tested, so live results may differ.
- **It does not see damage**, such as lines down, crews available or how many customers are out now.
- **The 2022 data stops on November 12**, so the range was adjusted with little early-winter weather.
- **Five Midwest states only.** It has not been tested anywhere else.
- Weather comes from one point per county (see `docs/data-notes.md`, #9).

## What the website shows

**"If the power went out now"** on the backup screen runs this same model on today's weather forecast.
None of the results here measure that: every test above used weather records, not forecasts.

The map and the storm replay cover March 28 to 31, 2025, labeled as a past storm and not a live
forecast (`python -m src.storm_replay`). They show the prediction made at the start of each county's
longest major outage in those days, next to how long the power was really out.

- **In 47 of the 57 counties, the power was out longer than the high number.** The other 10 ended
  inside the range, and none ended before the low number.
- **The "could last many days" warning (high number over 24 hours) reached all 12 counties that were
  out for over a week.** But 50 of the 57 counties got it, so it did not show which would be out longest.
- The highest number for any county was 93 hours. Twelve counties were out for over 400 hours.
- 31 of the 57 counties had no ice in their weather data. They are in the south and lost power on
  March 30 and 31, after the ice storm began in the north.
- Picking each county's *longest* outage uses hindsight, and makes the model look worse than picking
  a random one would. It is the outage families there would remember.
