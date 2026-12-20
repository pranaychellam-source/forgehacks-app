# Data notes: problems we found and what we did

A running log of problems in the outage data and how we handled each one. Add a row every time
you find something. This feeds the README's "Limits" section and the Devpost "Challenges" section.

Source: EAGLE-I county outage data (Oak Ridge National Laboratory), one reading per county every
15 minutes. Numbers below are from `data/processed/events.parquet` (659,465 events) and
`major_events.parquet` (299,179 events) as of Dec 20, 2026.

## Problems found

| # | Found | Problem | Example | What we did | Numbers |
| --- | --- | --- | --- | --- | --- |
| 1 | Dec 20 | Column name changed between years | 2014–2022 files call customers out `sum`; 2024–2025 call it `customers_out` | Renamed both to `customers_out` | All years |
| 2 | Dec 20 | No customer total per county in the 2014–2022 files (only per state) | `coverage_history.csv` is state-level | Used `total_customers` from the 2024 file for every year | 54 county codes in older years are not in the 2024 file, so their events are skipped |
| 3 | Dec 20 | Fake months-long outages in small counties: a utility map showing a handful of customers out kept an event "open" for months | Hudspeth and Dimmit, Texas: about 5,400 hours (7 months). Mellette, South Dakota: 3,069 hours with a peak of only 49 customers out | Event now ends when customers out falls below the larger of 0.1% of customers or 25 customers, for 2 hours | Those events no longer appear; the longest events are now real disasters (see #6) |
| 4 | Dec 20 | Events cut off at the end of a data file, so their real length is unknown | Any event still running at 23:45 on Dec 31 | Flagged `censored` and left out of training | 452 events |
| 5 | Dec 20 | Missing data | 2014 starts in November; 2014–2021 files miss the last day of each year; 2022 stops on Nov 12; 2023 not downloaded yet | Censored flag covers events cut off at the ends. Get the 2023 file ([OSTI 2297398](https://www.osti.gov/biblio/2297398)) | No 2023 at all yet |
| 6 | Dec 20 | Very long tails after real disasters: a few hundred destroyed or flooded homes keep an event open for months after most power is back | Lafourche, Louisiana (Hurricane Ida, 2021): 81 days. Warren, Mississippi: 133 days from Feb 2020 | Open. Plan: also measure hours until 90% of the peak is restored, and train on that | 59 major events over 30 days; 19 over 60 days |
| 7 | Dec 20 | Events already running when a file starts get a start time that is too late, so they look shorter | Events starting in the first 2 hours of Jan 1 | Open. Plan: flag them like censored events | 228 events, 109 of them major |
| 8 | Dec 20 | Most "major" events are short blips, not storms | Median major event lasts 2.5 hours; 90% end within about 20 hours | Open. The model must not just learn "most outages are short". Report errors separately for long storm outages (over 24 hours) | 841 major events over 7 days |

## Checks that pass

- March 2025 northern Michigan ice storm: the event lasted 23.6 days in Cheboygan, 21.3 days in
  Montmorency and 18.7 days in Otsego, each starting March 29, 2025. This is each county's largest
  March event and is in `major_events`.
