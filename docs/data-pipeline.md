# Rebuild the data and the model

You don't need any of this to run the website, because the finished tables and the model are in the
repo. Run every command from the main folder, with the virtual environment active (see "Set up and
run" in the [README](../README.md)).

## Build the outage events

1. Download the EAGLE-I county outage files and put them in `data/raw/` (never committed):
   `eaglei_outages.zip` (2014 to 2022), `eaglei_outages_2024.zip` and `eaglei_outages_2025.csv`.
   There is no 2023 file.
2. With the virtual environment active, run `python -m src.events` (takes about 3 minutes).

The two tables it writes are committed, so you only need the raw files to rebuild them.

- `data/processed/events.parquet`: one row per outage event with county, state, start, end,
  duration in hours, `hours_to_90`, peak customers out, the county's customer count, and
  `censored` and `start_censored` flags. An event starts when more than 1% of a county's
  customers are out. It ends once fewer than the larger of 0.1% of customers or 25 customers
  are out for 2 hours. `hours_to_90` is the hours from the start until customers out falls to
  10% of the peak or less. An event is `censored` when it is still going where a data file
  stops, so its true end is unknown, and `start_censored` when it starts in the first 2 hours
  of a file, so it may have begun earlier.
- `data/processed/major_events.parquet`: the events the model trains on. These are events
  with neither flag that peaked at 5% or more of the county's customers or at 1,000 or more
  customers out. The model predicts both `hours_to_90` and the full duration. Accuracy is
  always reported separately for events over 24 hours, because most events are short.

Each county's customer count is `total_customers` from the 2024 file, used for every year.
The script prints major events per year, the 10 longest major events, and a check that the
March 2025 ice-storm events in Cheboygan, Otsego and Montmorency counties, Michigan, each
lasted more than two weeks.

## Get the weather for each event

Run `python -m src.weather`. For each major event it gets hourly weather from the Open-Meteo
historical archive at the county's 2020 centre of population (Census file
`CenPop2020_Mean_CO.txt`, downloaded automatically). It covers the 12 hours before and the 12
hours after the event starts, since ice and wind often build up before lines fail. For each
12 hours (columns ending `_before` and `_after`) it records minimum and mean temperature, total
rain, total snowfall, highest wind gust, and an ice signal. The ice signal is the number of
hours, and millimetres of rain, falling while the temperature is between -2 and 1 °C.

- **States:** with no options it does Michigan, Ohio, Wisconsin, Indiana and Illinois. Pick
  states with `--states`, as postal codes or full names (`--states OH IN`), or use `--all` for
  every state, with those five first.
- **One file per person:** results go to `data/processed/weather_<name>.parquet`. The name is
  your computer login name unless you pass `--name`. Teammates can fetch different states at
  the same time without overwriting each other. Commit your own file.
- **Merge:** `python -m src.merge_weather` combines everyone's `weather_<name>.parquet` files
  into `data/processed/weather.parquet`, the table the model uses. Pull first, so you merge
  everyone's latest files, then commit `weather.parquet`.
- **Daily limit:** Open-Meteo's free tier allows 10,000 calls a day, counted per network
  address, so two people on the same Wi-Fi share one limit. The script works out which days
  each county's events need, skips days already cached, and groups the rest into requests of
  up to 14 days (one call each). It stops by itself after 9,000 calls a day (GMT). Run the
  same command the next day and it carries on where it stopped. All states need about 183,000
  calls in all (about 21 days); the five Midwest states about 29,000.
- **Cache:** every response is cached in `data/cache/open-meteo/` (not committed), so nothing
  is fetched twice. `--budget 0` rebuilds your file from your cache without fetching. An event
  appears only once all the days it needs are fetched.

## Train and test the model

Run `python -m src.model` (about 15 seconds). It learns a low, middle and high outage length from
`major_events.parquet` and `weather.parquet` using 2014 to 2021, adjusts the range on 2022, tests on
2024 and 2025, and prints every number in [results.md](results.md). It also predicts the
hours left after 6, 12 and 24 hours without power. Both tables are committed, so you don't need
the raw data. It does not change the website. `python -m src.model --tune` compares model
settings using 2014 to 2021 only.

## Export for the website

- `python -m src.export_model` writes the trained model, and each county's customer count, usual outage
  length and map point, to `data/live_model.json`. Run it again after any change to the model or its data.
- `python -m src.storm_replay` writes the March 2025 replay to `public/data/county_predictions.json` (a few
  seconds). It covers the 57 Michigan counties with a major outage starting March 28 to 31, 2025 (GMT),
  using each county's longest one. The other 26 are grey on the map.
- `python -m src.county_predictions` replaces that file with **fake** numbers for testing. The map and the backup
  screen then say they are fake, and the home page hides its map.
- `python -m src.empower` downloads the Michigan patient counts, caches the raw answer in
  `data/cache/empower/` and writes `public/data/empower_counts.json`.
- `public/data/county_shapes.json` only needs rebuilding to draw another state (see the top of
  `src/county_shapes.py`).
