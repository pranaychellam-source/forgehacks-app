# Data notes: problems we found and what we did

A running log of problems in the outage data and how we handled each one. Add a row every time
you find something. This feeds the README's "Known limitations" section and the Devpost "Challenges" section.

Source: EAGLE-I county outage data (Oak Ridge National Laboratory), one reading per county every
15 minutes. Numbers below are from `data/processed/events.parquet` (659,465 events) and
`major_events.parquet` (299,051 events) as of Dec 20, 2026.

## Problems found

| # | Found | Problem | Example | What we did | Numbers |
| --- | --- | --- | --- | --- | --- |
| 1 | Dec 20 | Column name changed between years | 2014–2022 files call customers out `sum`; 2024–2025 call it `customers_out` | Renamed both to `customers_out` | All years |
| 2 | Dec 20 | No customer total per county in the 2014–2022 files (only per state) | `coverage_history.csv` is state-level | Used `total_customers` from the 2024 file for every year | 54 county codes in older years are not in the 2024 file, so their events are skipped |
| 3 | Dec 20 | Fake months-long outages in small counties: a utility map showing a handful of customers out kept an event "open" for months | Hudspeth and Dimmit, Texas: about 5,400 hours (7 months). Mellette, South Dakota: 3,069 hours with a peak of only 49 customers out | Event now ends when customers out falls below the larger of 0.1% of customers or 25 customers, for 2 hours | Those events no longer appear; the longest events are now real disasters (see #6) |
| 4 | Dec 20 | Events cut off at the end of a data file, so their real length is unknown | Any event still running at 23:45 on Dec 31 | Flagged `censored` and left out of training | 452 events |
| 5 | Dec 20 | Missing data | 2014 starts in November; 2014–2021 files miss the last day of each year; 2022 stops on Nov 12; 2023 not downloaded yet | Censored flag covers events cut off at the ends. Get the 2023 file ([OSTI 2297398](https://www.osti.gov/biblio/2297398)) | No 2023 at all yet |
| 6 | Dec 20 | Very long tails after real disasters: a few hundred destroyed or flooded homes keep an event open for months after most power is back | Lafourche, Louisiana (Hurricane Ida, 2021): 81 days in all, but 90% restored after 25 days. Warren, Mississippi: 133 days from Feb 2020, 90% restored after 19 hours | Added `hours_to_90`: hours from the start until customers out is at 10% of the peak or less, counting only actual readings. The model predicts both `hours_to_90` and the full duration. Errors are always reported separately for events over 24 hours | By duration: 59 major events over 30 days, 19 over 60 days. By `hours_to_90`: 21 over 30 days, 6 over 60 days. Some stay long by both measures, e.g. the 2019 Mississippi River flood in Tensas and Concordia, Louisiana (about 79 days to 90%) |
| 7 | Dec 20 | Events already running when a file starts get a start time that is too late, so they look shorter | Events starting in the first 2 hours of a data file (Jan 1 of each year, and Nov 1, 2014) | Flagged `start_censored` and left out of training (`major_events`) | 260 events, 128 of them big enough to be major |
| 8 | Dec 20 | Most "major" events are short blips, not storms | Median major event lasts 2.5 hours; 90% end within about 20 hours | Still a problem. Errors are reported separately for outages over 24 hours, and the model does much worse on them: 58% outlast its high number (see `results.md`) | 841 major events over 7 days |
| 9 | Dec 20 | Weather comes from one point per county, so it can miss what happened in other parts of a large county | Weather is taken at the county's 2020 centre of population (Census `CenPop2020_Mean_CO.txt`), where most people live, not the geographic middle. In a big county, a storm or band of freezing rain can hit one end and miss the centre; lake-effect snow and hilly ground make it worse | Open. Accepted for now: one point per county keeps it to about 174,000 calls for all states. Later, could add a second point for the largest counties or take the worst of several points | Applies to every county; matters most for large western counties and the Upper Peninsula of Michigan |
| 10 | Dec 22 | The model learns only from outages that became major, but nobody knows at the start whether one will | An outage starts at 1% of customers out; "major" depends on its later peak | Open. The peak is never given to the model, but its predictions still assume the outage becomes major. Stated in `results.md` | All 39,162 events with weather |

## Checks that pass

- March 2025 northern Michigan ice storm: the event lasted 23.6 days in Cheboygan, 21.3 days in
  Montmorency and 18.7 days in Otsego, each starting March 29, 2025. This is each county's largest
  March event and is in `major_events`.
