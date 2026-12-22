# Lifeline Hours

**When a storm knocks out power, how long can your oxygen machine keep running, and will the power be back before it stops?**

Lifeline Hours estimates how long a storm outage may last in a Michigan county, compares that with
how long a family's home medical equipment can run on backup, and gives them a plan while their
phones still work. It also shows county emergency managers where people who rely on powered
equipment face the longest outages.

**Try it:** https://forgehacks-app.onrender.com (free hosting: the first visit after a quiet spell
takes about a minute to wake up).

The app covers all 83 Michigan counties. The model is trained and tested on five Midwest states. Built at ForgeHacks, December 2026 (AI for Social Good).

> Work in progress. Not an official warning and not medical advice. In an emergency, call 911.

## Run the web page

1. Install Node.js 22 or newer.
2. Copy `.env.example` to `.env` and paste your Gemini API key (free at https://aistudio.google.com).
3. Run `npm start` and open http://localhost:3000.

There are three pages in the same style, with shared styles in `public/site.css`:

- `/` tells the story of the March 2025 ice storm. Scrolling turns the counties dark and brings them back
  on the day each one really got power back (`public/story.js`). `tests/test_home_page.py` checks every
  number written on the page against the data. If the predictions file ever holds fake numbers, the map
  is not shown.
- `/check.html` is the backup screen, described next.
- `/map.html` is the county map, described further down.

On the backup screen, pick a machine, a battery and a Michigan county, and it shows
"Your backup lasts about X hours. This outage may last Y to Z hours", with a clear warning when the
backup is shorter than the longest likely outage. The high number is not a safe upper limit, so the
page never says the backup is enough or that staying home is safe. Over 24 hours it warns that the
outage could last many days and says to arrange a place with power now. Otherwise, a backup that
outlasts the high number still gets "outages can last longer", so have a place to go. It also shows each row's source and note.
Machines and batteries come from `data/devices.csv`. Only batteries that work with the chosen
machine are offered, and the server refuses any other pair: the `works_with` column says `any` for
power stations with a wall-type outlet, or lists the machine ids the battery fits, separated by `;`.
For the replay, outage hours come from `public/data/county_predictions.json`. They replay **a past storm, not a live
forecast**, and the page says so and shows how long the power was really out. The server runs the arithmetic in
Python (`src/runway_screen.py`), using `.venv` if it exists and `python3` otherwise, so Python 3
is needed too. Example: a Jackery Explorer 1000 running a Philips EverFlo gives about 2.4 hours.

Under the result, the page asks Gemini for a short plan (see "How AI is used" below). If Gemini is
busy or its plan fails our safety check, the server tries twice more with `gemini-flash-lite-latest`.
If that fails too, or there is no API key, the page shows a plan we wrote ourselves, labelled as not
written by AI. The server's log says why each try failed.
To protect our Gemini quota, one visitor can ask for 12 AI plans in 10 minutes, and all visitors together
for 60. Past that they get our own plan (`plan-limit.js`).

### If the power went out now

The backup screen has two choices: the March 2025 storm replay, and "If the power went out now" for any
Michigan county. **It does not predict whether the power will go out. It estimates how long a major
outage might last if one started now. Its accuracy with live forecasts has not been tested**: the model
was tested with weather records, not forecasts.

- **Weather:** the visitor's browser fetches the forecast from Open-Meteo (free, no key), because our web
  server could not get it from there. It asks for the hours around now, in GMT, at the same county point
  the training weather came from. Open-Meteo therefore sees the visitor's network address and county.
- **Checks:** the browser sends the forecast to our server, where `src/live.py` checks the place, units
  and hours, and that each number it uses is possible weather. The server makes the prediction.
- **Model:** the web server needs only plain Python. `python -m src.export_model` writes the trained
  model, and each county's customer count, usual outage length and map point, to `data/live_model.json`
  (committed). Run it again after any change to the model or its data. `tests/test_live.py` checks that
  it gives the same low, middle and high as the real model on every Michigan outage from 2024 and 2025.
- **No saved weather:** every estimate uses a newly fetched forecast, and the page shows when it was
  fetched. If it can't be fetched or fails a check, the page says so and offers the replay. It never
  shows old or made-up numbers.
- **AI plan:** written for today. The prompt says the power may still be on, and describes the
  county's forecast in words.

### County map

With the app running, open http://localhost:3000/map.html. A switch picks what colors
each Michigan county: "What our model warned" (was the high number over 24 hours, our "could last many
days" warning) or "What really happened" (how long the power was out). A line above it, counted from
the same data, says how often the warning was given. Picking a county shows all its hours.

**The map and the replay show the March 2025 ice storm. They are not a live forecast**, and a banner says so.
Next to each prediction they show how long the power was really out. Both pages read these two files:

- `public/data/county_predictions.json`: the hours for each county, written by
  `python -m src.storm_replay` (a few seconds, with the virtual environment active). The model learned
  from 2014 to 2021 and was adjusted on 2022, so it never saw this storm. It covers the 57 Michigan
  counties with a major outage starting March 28 to 31, 2025 (GMT), using each county's longest one.
  The other 26 are grey. `python3 -m src.county_predictions` replaces the file with fake numbers for
  testing; the pages then say they are fake.
- `public/data/county_shapes.json`: the county outlines, from US Census Bureau boundaries packaged
  by us-atlas. It only needs rebuilding to draw another state (see the top of `src/county_shapes.py`).

## Run the data and model code

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest
```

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
2024 and 2025, and prints every number in [docs/results.md](docs/results.md). It also predicts the
hours left after 6, 12 and 24 hours without power. Both tables are committed, so you don't need
the raw data. It does not change the website. `python -m src.model --tune` compares model
settings using 2014 to 2021 only.

## Data sources

- EAGLE-I county power outage data, 2014 to 2025 (US Department of Energy / Oak Ridge National Laboratory)
- Open-Meteo historical weather archive (hourly, by county centre of population)
- US Census Bureau 2020 county centres of population
- HHS emPOWER: Medicare patients using electricity-dependent medical equipment, per county
  (public REST service, de-identified, updated monthly). `python -m src.empower` downloads Michigan,
  caches the raw answer in `data/cache/empower/` and writes `public/data/empower_counts.json`,
  which the county map shows. Medicare covers mostly people 65 and over, so these counts are a
  floor: the real number of people on such equipment is higher.
- `data/devices.csv`: power draw of common home medical devices and capacity of common backup
  batteries, each with a source link. Rows marked "Our estimate" are worked out from official
  battery and runtime figures. The runway uses `watts_max` when it exists, so it never overstates
  the hours. Home dialysis is left out because we found no published power draw.

## How AI is used

Design rule: the language model writes only words; every number comes from data or code.

- **AI-written plan** (`src/plan.py`, `/api/plan` in `server.js`). After the runway result, Gemini
  writes four to six steps for the family. The prompt names only the kind of machine and battery,
  the county, whether the backup will last and, for "now", today's weather in words; it contains no numbers. What comes back is checked
  in Python before anyone sees it: any digit (in any script), or any wording like
  "stay home", "shelter in place", "ride it out" or "long enough", rejects the whole plan, however
  long the backup lasts. The 911 line under
  the steps is fixed text from our code, never from the model. Tests: `tests/test_plan.py`.
  After three failed tries the page shows `OUR_PLAN` from `src/plan.py`, which people wrote, not AI. It
  must pass the same check. The retries are in `plan-writer.js`, tested in `tests/plan-writer.test.mjs`.
- **Outage prediction model** (`src/model.py`). Machine learning predicts how long a major outage
  will last in a county: a low, middle and high number of hours. It is three gradient-boosted tree
  models (scikit-learn `HistGradientBoostingRegressor`, quantile loss at the 10th, 50th and 90th
  percentiles, on log hours), trained on 26,824 outages from 2014 to 2021. They see only what is
  known when an outage starts: the county, its number of customers, the month, weekday and hour,
  the weather in the 12 hours before and after the start, and the county's usual outage length.
  The range is then widened or narrowed on 2022 so that about 10% of outages fall under the low
  number and 10% over the high one. It is tested on 2024 and 2025, which nothing was fitted to.
  Separate models predict the hours left once the power has been out for 6, 12 or 24 hours.
  These numbers are what the map, the storm replay and the live estimate show. For the website,
  `src/export_model.py` writes the trained trees to `data/live_model.json`, so the server needs
  only plain Python. See Results and Limits below.

## Results

Tested on 8,307 major outages from 2024 and 2025 that the model never saw. Full tables, including
where it does badly, are in [docs/results.md](docs/results.md).

- When an outage starts, the model's average miss is 8.3 hours. Using the county's usual outage
  length instead misses by 9.5 hours. For outages over 24 hours, it is 50.0 against 56.0.
- 80% of all outages ended inside its low-to-high range, but only 42% of those over 24 hours did.
  The rest lasted longer than the high number, so it is **not a safe upper limit**.
- After 12 or 24 hours without power, it is hardly better than the county's usual length.
- In the March 2025 ice storm its highest guess was under 4 days. The outages lasted 19 to 24 days.

## Limits

- **The high number is not a safe upper limit.** 58% of test outages over 24 hours lasted longer than it.
  In the March 2025 ice storm that happened in 47 of 57 counties. So the app never says a backup is
  enough, and always says to have a place with power to go to.
- **It warns often.** Our "could last many days" warning (a high number over 24 hours) caught 82% of the
  long test outages, but was right only 31% of the time. In the ice storm it warned all 12 counties that were out for
  over a week, and also 38 others. It could not tell days from weeks.
- **It does not predict whether the power will go out.** It estimates how long a major outage might last.
  It learned only from outages that became major, which nobody knows at the start.
- **Live accuracy is untested.** We tested with weather records. Live, the app uses a forecast.
- **It does not see damage**, repair crews or how many customers are out now.
- **Weather is one point per county**, so it can miss what happened at the other end of a large county.
- **Five Midwest states only**, with no 2023 data. Late 2022 is missing too.
- **"Back" means nearly every customer in the county.** Many homes get power back sooner.
- **Battery hours are estimates.** We assume 85% of a battery's energy reaches the machine, and some
  power figures are our own estimates, marked in `data/devices.csv`. Old or cold batteries last less.
- **Patient counts cover Medicare only**, so the real number of people on powered equipment is higher.
- **The AI plan is general advice, not medical advice.** Our word checks catch numbers and "stay home"
  wording, but cannot judge every sentence.

More detail is in [docs/results.md](docs/results.md) and [docs/data-notes.md](docs/data-notes.md).

## Security

There are no accounts, passwords or database: visitors' choices are not stored. The Gemini key
lives only in `.env` (never committed) and in the host's settings, and is used only by the server.
`server.js` serves only files inside `public/`, refuses calls to the API from other websites,
limits each visitor to 60 API calls a minute (and 12 AI plans in 10 minutes), runs at most 6
Python helpers at once, sends security headers with a Content-Security-Policy that allows only
each page's own script, and answers a broken request with an error instead of crashing. Pages
write text with `textContent`, never as HTML. `tests/server-security.test.mjs` attacks a running
server to check all of this.

## Built during the event

A generic starter page and server (no project logic) was set up on Dec 19; everything else was
written during ForgeHacks (Dec 20 to 27, 2026), with help from Claude Code. The font is Archivo, under the
SIL Open Font License (`public/fonts/OFL.txt`).
