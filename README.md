# Lifeline Hours

**When a storm knocks out power, how long can your oxygen machine keep running, and will the power be back before it stops?**

Lifeline Hours predicts how long a storm outage is likely to last in a US county, compares that with
how long a family's home medical equipment can run on backup, and gives them a plan while their
phones still work. It also shows county emergency managers where people who rely on powered
equipment face the longest outages.

Built for Michigan, works for any US county. Built at ForgeHacks, December 2026 (AI for Social Good).

> Work in progress. Not an official warning and not medical advice. In an emergency, call 911.

## Run the web page

1. Install Node.js 22 or newer.
2. Copy `.env.example` to `.env` and paste your Gemini API key (free at https://aistudio.google.com).
3. Run `npm start` and open http://localhost:3000.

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

## Data sources (planned)

- EAGLE-I county power outage data, 2014 to 2025 (US Department of Energy / Oak Ridge National Laboratory)
- Open-Meteo historical weather
- HHS emPOWER counts of electricity-dependent Medicare patients by ZIP code

## How AI is used

To be written as the project is built. Design rule: the language model writes only words;
every number comes from data or code.

## Results

To be filled in with test results, including where the model does badly.

## Limits

To be written.

## Built during the event

A generic starter page and server (no project logic) was set up on Dec 19; everything else was
written during ForgeHacks (Dec 20 to 27, 2026), with help from Claude Code.
