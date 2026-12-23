# Lifeline Hours

**When a storm knocks out the power, will your backup battery outlast the outage?**

Lifeline Hours is for families who rely on powered medical equipment at home, like oxygen machines and
ventilators. It estimates how long a major storm outage may last in a Michigan county, compares that
with how long their machine can run on a backup battery, and gives them a plan while their phones still
work. It also shows where the most people who rely on powered equipment live.

**Live site:** https://forgehacks-app.vercel.app (backup: https://forgehacks-app.onrender.com)

Built for **ForgeHacks, December 2026**, AI for Social Good track.

> Not an official warning and not medical advice. In an emergency, call 911.

<!-- Screenshots live in docs/screenshots/. Replace a file there to update a picture here. -->
<p align="center">
  <a href="https://forgehacks-app.vercel.app"><img src="docs/screenshots/home-desktop.png" alt="Lifeline Hours home page: 23 days of outage, 2.4 hours of battery, over a stormy night with power lines and one lit house" width="820"></a>
</p>

| On a phone | Check my backup | The AI-written plan |
| :---: | :---: | :---: |
| <img src="docs/screenshots/home-phone.png" alt="The home page on a phone" width="190"> | <img src="docs/screenshots/check-my-backup.png" alt="The backup screen: a battery that lasts 2.4 hours next to an outage that lasted 23.6 days, with a red warning" width="390"> | <img src="docs/screenshots/ai-plan.png" alt="A plan written by AI that names two hospitals and when to leave, and ends with a fixed line about calling 911" width="260"> |

---

## Contents

- [Why we built this](#why-we-built-this)
- [The problem](#the-problem)
- [The storm, replayed](#the-storm-replayed)
- [Features](#features)
- [How it works](#how-it-works)
- [Built with](#built-with)
- [How AI is used](#how-ai-is-used)
- [Results](#results)
- [Known limitations](#known-limitations)
- [Security](#security)
- [Set up and run](#set-up-and-run)
- [Data sources](#data-sources)
- [Credits and disclosures](#credits-and-disclosures)
- [License](#license)
- [Repository map](#repository-map)

---

## Why we built this

About a year ago, the power went out at home for one of us for a couple of days, and it felt like ages. Their
grandma, who lives about an hour away, depended on a machine that needs power.
They overheard their parents saying on the phone that the machine's battery had to be replaced, or
bad things would happen. It was really scary.

Lifeline Hours is for families in that spot. It tries to answer two questions early: how long could the power
be out, and will the battery last that long?

## The problem

| | |
| --- | --- |
| **Outages can last weeks.** | In the March 2025 ice storm, it took **23.6 days** until nearly every customer in Cheboygan County, Michigan, had power back. |
| **Batteries last hours.** | A Jackery Explorer 1000 power station runs a Philips EverFlo home oxygen machine for about **2.4 hours**. |
| **Many people depend on power to stay well.** | **109,332** people on Medicare in Michigan use electricity-dependent medical equipment, and **3,562** of them live in the 12 counties that were out for over a week. ([HHS emPOWER](https://empowerprogram.hhs.gov/empower-rest.html)) |
| **The time to plan is short.** | Once phones die, it is much harder to find a place with power and get there. |

## The storm, replayed

The home page replays the storm as you scroll. Each county goes dark, then lights up again on the day it
really got its power back.

<p align="center">
  <img src="docs/screenshots/storm.gif" alt="Animation: Michigan counties go dark, 50 of 57 turn red for our warning, and the northern counties stay dark for weeks while the rest light up" width="760">
</p>

| What our model warned | What really happened |
| :---: | :---: |
| <img src="docs/screenshots/map-warned.png" alt="Map: 50 of 57 counties in orange got the could last many days warning" width="380"> | <img src="docs/screenshots/map-actual.png" alt="Map: the darkest counties, in the north, were out for two weeks or more" width="380"> |
| Orange: "this could last many days" | Darker blue: out for longer. Grey: no major outage |

It warned **all 12 counties that were out for over a week**. But it warned 50 of 57 counties in total, so it
could not tell which would wait days and which would wait weeks.

## Features

- **Check my backup.** Pick a machine, a battery and a county. See how long the battery lasts next to how
  long the outage may last. Only batteries that fit the machine are offered.
- **If the power went out now.** An estimate for any of Michigan's 83 counties, from today's weather forecast.
- **The power is out now.** Type in how long it has been out and how many customers are out, from an outage map. Our storm
  check-in estimates how many more hours it might last, and you can check again as the numbers change.
- **March 2025 replay.** What we would have said as the ice storm hit and one day in, next to what really happened.
- **A plan made for one family.** Steps written by AI for that machine, battery and county, and for what the
  family tells us: whether they have a ride, whether the person is alone, and whether they have a spare oxygen
  tank. It names the nearest hospitals, says when to leave, and always ends with a fixed line about calling 911.
- **Keep the plan.** Copy it, print it, or send it to someone from a phone, before the phones go down.
- **Storm map.** Our warnings, the real outage lengths, and how many people in each county rely on powered
  equipment.
- **Never an all clear.** However long the backup lasts, the app never says it is enough. It always says to
  have a place with power to go to.

## How it works

```mermaid
flowchart LR
    A[Past outages<br/>EAGLE-I, 2014 to 2025] --> C[Outage model<br/>low, middle, high hours]
    B[Weather<br/>12 hours before and after] --> C
    D[Your county and<br/>today's forecast] --> C
    E[Your machine<br/>and battery] --> F[Battery hours<br/>plain arithmetic]
    C --> G{Compare}
    F --> G
    G --> H[Warning<br/>fixed words we wrote]
    G --> I[Gemini writes a plan<br/>words only]
    I --> J{Safety check<br/>in our code}
    J -- passes --> K[Plan + 911 line]
    J -- fails 3 times --> L[Our own plan<br/>+ 911 line]
```

| Step | What happens | File |
| --- | --- | --- |
| 1. Find outages | Turns 15-minute readings of customers without power into outages with a start and an end. | `src/events.py` |
| 2. Add weather | Temperature, rain, snow, wind gusts and an ice signal for the 12 hours before and after each start. | `src/weather_bulk.py` |
| 3. Train | Learns a low, middle and high length from 31,378 outages in five Midwest states. | `src/model.py` |
| 3b. Train the storm check-in | Learns the hours left once the power is out, from how many customers are out. Uses 223,593 outages in 48 states and DC. | `src/checkins.py`, `src/checkin_model.py` |
| 4. Predict live | Runs the same models in plain Python on the web server, with today's forecast. | `src/live.py` |
| 5. Battery hours | Battery size × 85% ÷ the highest power draw we have for the machine. | `src/runway.py` |
| 6. Compare | Picks the warning. A high number over 24 hours always means "could last many days". | `src/runway_screen.py` |
| 7. Write the plan | Builds the prompt, then checks what the AI wrote. | `src/plan.py`, `src/plan_rules.py` |
| 8. Add the real facts | Puts hospital names, phone numbers and battery hours where the AI left markers. | `src/places.py` |

**What happens when you ask about today:**

```mermaid
sequenceDiagram
    participant Y as Your browser
    participant O as Open-Meteo
    participant S as Our server
    participant G as Gemini
    Y->>O: Forecast for this county
    O->>Y: Hourly weather
    Y->>S: Forecast, machine and battery
    S->>S: Check the weather, predict, compare
    S->>Y: Hours and warning
    S->>G: The situation in words, with no numbers
    G->>S: A plan
    S->>S: Reject numbers, invented places and "stay home" advice
    S->>S: Swap markers for real hospitals and hours
    S->>Y: Plan and the fixed 911 line
```

If the forecast can't be fetched or looks wrong, the page says so and offers the replay. It never shows old or
made-up numbers. Open-Meteo sees the visitor's network address and county, and the page says that too.

## Built with

We did not write any of these. The website itself uses no packages: the server is plain Node.js and Python,
and the pages are plain HTML, CSS and JavaScript.

| Python library | What we use it for |
| --- | --- |
| `pandas` | Outage and weather tables |
| `numpy` | Number work in the model |
| `pyarrow` | Reading and writing the `.parquet` data files |
| `scikit-learn` | Training the outage model |
| `certifi` | Secure downloads of the outage and weather data |
| `omfiles`, `fsspec` | Reading Open-Meteo's past weather files |
| `pytest` | Running the tests |

| Outside service | What we use it for |
| --- | --- |
| Google Gemini (`generativelanguage.googleapis.com`) | Writing the plan's words |
| Open-Meteo (`api.open-meteo.com`, and its open data on AWS) | Today's forecast and past weather (ERA5) |
| Vercel and Render | Hosting the website |

The county outlines come from us-atlas (ISC license) and the font is Archivo. See [Data sources](#data-sources)
for the data.

## How AI is used

Design rule: **the language model writes only words. Every number comes from data or code.**

| | Outage model | Gemini |
| --- | --- | --- |
| **Job** | Estimate how long the outage may last | Turn the result into clear steps |
| **Type** | Gradient-boosted decision trees that we trained | A large language model |
| **What it sees** | County, date and time, weather, and the county's usual outage length. Once the power is out: how long it has been, and how many customers are out in the county and the state | The kind of machine and battery, facts about that machine, the county, whether the backup will last, the family's answers, and today's weather in words |
| **What it never sees** | The most customers that will lose power, because nobody knows that during an outage | Any number |
| **How we check it** | Tested on 8,307 outages it had never seen | Digits, "stay home" advice, "you are safe" wording, a place it named itself, skipping a required fact, or dangerous advice rejects the whole plan. [We tried to break these checks](docs/plan-safety.md) |

**How the plan gets real places without the AI making them up.** Gemini writes a marker, such as `[HOSPITAL]` or
`[LEAVE_TIME]`, wherever a real fact belongs. Our code swaps in the fact: the nearest hospitals from
`data/hospitals.csv`, the 211 helpline, the battery hours, and a time to leave. The time to leave is our own
rule: by the time half the backup is used, or for a CPAP, before the first night the battery can't cover
(we assume 8 hours of sleep). A plan that leaves out the hospital, the helpline, the battery hours or the time
to leave is rejected as too general, and so is one that ignores the family having no ride, being alone, or their answer
about a spare tank.

**We tried to break the plan checks.** We slipped dangerous advice, such as running a generator in the garage, into good
plans to see what our checks would miss. The old checks let 88 of 100 through. We rewrote them, and **8 of 100** got
through on a set that was not used while writing them. The new checks also threw out 3 of 12 real Gemini plans, and
then Gemini tries again or the family gets our own plan. These dangerous plans are made up, by another Claude session.
All 8 misses and the limits are in [docs/plan-safety.md](docs/plan-safety.md).

**The outage models in more detail.** For when an outage starts (`src/model.py`): three gradient-boosted tree models (scikit-learn
`HistGradientBoostingRegressor`, quantile loss at the 10th, 50th and 90th percentiles, on log hours), trained
on 31,378 outages from 2014 to 2022. The range is then adjusted on 2023, so that about 10% of outages fall
under the low number and 10% over the high one. It is tested on 2024 and 2025, which nothing was fitted to.
Once the power is out, a second set (`src/checkin_model.py`) predicts the hours left at any moment, and also uses
how many customers are out. We compared it with TabICL, a pre-trained model for tables, which did no better.
`src/export_model.py` writes the trained trees to `data/live_model.json` and `data/checkin_model.json`, so the
web server needs only plain Python.

If Gemini is busy or its plan is rejected, the server tries twice more with a faster Gemini model. If
the main model is over its limit, busy or too slow, the faster one takes every try for the next 10 minutes. After three failed tries,
the page shows a plan from our own code, built from the same facts for that machine and county. The same happens after 12 plans per visitor in 10
minutes, or 60 for everyone, which protects our free quota.

**"Why this answer?"** A panel under every result, closed until you open it, shows the battery arithmetic, where the outage
hours came from, the rule behind the message, and the checks this plan passed. The list of checks comes from the
code that ran them. If the plan is our own and not the AI's, the panel says so and why.

<p align="center">
  <img src="docs/screenshots/why-this-answer.png" alt="The opened panel: the battery math, where the outage hours come from, why this message shows, and the list of checks the plan passed" width="420">
</p>

## Results

Tested on **8,307 major outages from 2024 and 2025** that the model never saw.

| When an outage starts | Our model | County's usual outage length |
| --- | --- | --- |
| Average miss, all outages | **8.2 hours** | 9.5 hours |
| Average miss, outages over 24 hours | **48.5 hours** | 56.0 hours |
| Ended inside the range, all outages | 81% | 84% |
| Ended inside the range, outages over 24 hours | **48%** | 46% |

**Once the power is out, knowing how many homes are out makes it much better.** Average miss in the hours
left, for outages that lasted over 24 hours:

| Already out | Our storm check-in | County's usual hours left | Our model without the customer counts |
| --- | --- | --- | --- |
| 6 hours | **29 hours** | 43 hours | 40 hours |
| 12 hours | **25 hours** | 35 hours | 35 hours |
| 24 hours | **20 hours** | 31 hours | 29 hours |

**The March 2025 ice storm, which it had never seen:**

| County | At the start: low, middle and high | A day in: hours left, low, middle and high | What really happened |
| --- | --- | --- | --- |
| Cheboygan | 3, 42 and 117 hours | 65, 143 and 216 hours | 566 hours (23.6 days) |
| Montmorency | 3, 25 and 97 hours | 49, 154 and 343 hours | 512 hours (21.3 days) |
| Otsego | 3, 39 and 114 hours | 59, 138 and 247 hours | 448 hours (18.7 days) |

A day in, the 12 counties it gave the longest waits were exactly the 12 that were out for over a week. But every
number was still far too low. Antrim County shows how far: at the start our range was 2 to 42 hours, and the outage
lasted 408 hours (17 days). Outages that long are very rare in the past data. That is why the app gives a "could last
many days" warning whenever the high number passes 24 hours, and never says a backup is enough. Every table is in [docs/results.md](docs/results.md).

## Known limitations

- **The high number is not a safe upper limit.** When an outage starts, 52% of those over 24 hours lasted longer than it.
  In the March 2025 ice storm that happened in 45 of 57 counties. So the app never says a backup is
  enough, and always says to have a place with power to go to.
- **It warns often.** Our "could last many days" warning (a high number over 24 hours) caught 86% of the
  long test outages, but was right only 29% of the time. In the ice storm it warned all 12 counties that were out for
  over a week, and also 38 others. At the start it could not tell days from weeks.
- **It does not predict whether the power will go out.** It estimates how long a major outage might last.
  It learned only from outages that became major, which nobody knows at the start.
- **Live accuracy is untested.** We tested with weather records. Live, the app uses a forecast.
- **It does not see damage** or repair crews. It knows how many customers are out only if you type it in.
- **Weather is one point per county**, so it can miss what happened at the other end of a large county.
- **Tested in five Midwest states only**, on outages from 2024 and 2025.
- **"Back" means nearly every customer in the county.** Many homes get power back sooner.
- **Battery hours are cautious estimates.** We use the highest power draw we could find for each machine, so
  one on a low setting can last much longer. We assume 85% of a battery's energy reaches the machine, and some
  power figures are our own estimates, marked in `data/devices.csv`. Old or cold batteries last less.
- **Patient counts cover Medicare only**, so the real number of people on powered equipment is higher.
- **Some parts are fixed on purpose.** The warnings, the 911 line and our own plans are words we wrote.
  The March 2025 replay and the patient counts are saved files, not live data.
- **We don't know which places are open or have power.** The plan always says to call first. Hospitals are
  picked by straight-line distance from the middle of where people live in the county, in Michigan only, so a
  closer one may exist, especially near a state line.
- **The AI plan is not medical advice.** Our checks let 8 of 100 made-up dangerous plans
  through in [our last blind test](docs/plan-safety.md), so new wording can still slip past them.

More detail is in [docs/results.md](docs/results.md) and [docs/data-notes.md](docs/data-notes.md).

## Security

There are no accounts, passwords or database: visitors' choices are not stored. The Gemini key
lives only in `.env` (never committed) and in the host's settings, and is used only by the server.
`server.js` serves only files inside `public/`, refuses calls to the API from other websites,
limits each visitor to 60 API calls a minute (and 12 AI plans in 10 minutes), keeps one
Python program open and lets visitors wait in line for it (at most 200), sends security headers with a Content-Security-Policy that allows only
each page's own script, and answers a broken request with an error instead of crashing. Pages
write text with `textContent`, never as HTML. `tests/server-security.test.mjs` attacks a running
server to check all of this.

## Set up and run

You need [Node.js](https://nodejs.org/) 22 or newer and Python 3.

```bash
git clone https://github.com/pranaychellam-source/forgehacks-app.git
cd forgehacks-app
cp .env.example .env      # then paste your free Gemini key from https://aistudio.google.com
npm start                 # open http://localhost:3000
```

There is nothing to install for the website. Without a key everything still works, but the plan is the
one our own code writes.

**Settings** (in `.env`, all optional):

| Name | What it does | If you leave it empty |
| --- | --- | --- |
| `GEMINI_API_KEY` | Lets Gemini write the plan | Our own plan is shown |
| `GEMINI_MODEL` | Gemini model for the first try | `gemini-flash-latest` |
| `GEMINI_FALLBACK_MODEL` | Faster model for the second and third tries | `gemini-flash-lite-latest` |
| `PYTHON` | Python program the server runs | The one in `.venv`, or `python3` |
| `PORT` | Port the website runs on | `3000` |

**Run the tests and the model:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest                      # data, model, safety and page tests
node --test tests/*.mjs     # web page tests
python -m src.model         # trains and tests the model for when an outage starts, about 15 seconds
python -m src.checkin_model # trains and tests the storm check-in, about a minute
```

Both print the numbers in [docs/results.md](docs/results.md), from tables that are in this repo. To rebuild those tables
from the raw files, see
[docs/data-pipeline.md](docs/data-pipeline.md).

## Data sources

| Source | What we use it for |
| --- | --- |
| [EAGLE-I](https://doi.org/10.6084/m9.figshare.24237376), Oak Ridge National Laboratory (US Department of Energy) | Customers without power in each county every 15 minutes, 2014 to 2025 |
| [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) | Today's forecast, and past weather for training: ERA5, from the EU's Copernicus Climate Change Service and ECMWF |
| US Census Bureau | County outlines (via us-atlas) and where people live in each county |
| [Michigan College of Emergency Physicians](https://www.mcep.org/wp-content/uploads/2025/12/Michigan-Emergency-Departments-2026.pdf) | Michigan hospitals with emergency rooms, 2026 list |
| [Medicare hospital list](https://data.cms.gov/provider-data/dataset/xubh-q36u) and hospitals' own websites | Hospital phone numbers |
| [Michigan 211](https://mi211.org/about-2-1-1/disasters) | The helpline that knows which shelters and warming centers are open |
| [American Lung Association](https://www.lung.org/blog/power-outage-preparation), [familydoctor.org](https://familydoctor.org/how-to-survive-an-extended-power-outage-with-home-medical-equipment), [FDA](https://www.fda.gov/drugs/emergency-preparedness-drugs/information-regarding-insulin-storage-and-switching-between-products-emergency) | Advice for each kind of machine |
| [HHS emPOWER](https://empowerprogram.hhs.gov/empower-rest.html) | People on Medicare who use electricity-dependent equipment, by county |
| Manufacturers and reviewers, linked in [`data/devices.csv`](data/devices.csv) | Power draw of 8 machines and size of 6 batteries. Home dialysis is left out because we found no published power draw. |

Problems we found in the data, and what we did about each one, are in [docs/data-notes.md](docs/data-notes.md).

## Credits and disclosures

**Team:** Devyani Shekhawat ([@pinkpancakeee](https://github.com/pinkpancakeee)) and Pranay Chellam
([@pranaychellam-source](https://github.com/pranaychellam-source)).

**AI tools used:** we are beginners. Claude Code, Anthropic's AI coding assistant, wrote the code, the tests, the web pages, and most of this README. We chose the problem, decided what the app should and should not say, ran the data downloads, and tested the site.
The finished app also uses Google Gemini to word the plan (see [How AI is used](#how-ai-is-used)).

**Built during a Devpost hackathon:** a generic starter page and server, with no project logic, was set up on Dec 19. Everything
else was made during ForgeHacks (Dec 20 to 27, 2026).

**Design:** the home page's scrolling story was inspired by a free MotionSites design. The artwork, words and code were made
for this project. The font is Archivo, under the SIL Open Font License (`public/fonts/OFL.txt`).

## License

Our code is open source under the [MIT License](LICENSE). The data, the county outlines and the Archivo font
belong to their sources and keep their own terms.

## Repository map

```
forgehacks-app/
├── server.js               Web server: pages, battery check, live estimate, AI plan
├── plan-writer.js          Tries the AI up to 3 times, then uses our own plan
├── plan-limit.js           Limits how many AI plans one visitor can ask for
├── python-helper.js        Keeps Python open for the server, and visitors in line
├── requirements.txt        Python packages for the data and model
├── .env.example            Settings you can change, with no real key in it
├── LICENSE                 MIT License
│
├── public/                 The website
│   ├── index.html          Home page: the storm story
│   ├── check.html          Check my backup
│   ├── map.html            Storm map
│   ├── site.css            Shared styles
│   ├── story.js            What the home page map shows at each point of the scroll
│   ├── nav.js              The bar at the top: menu and current section
│   ├── plan-text.js        The plan as plain text, to copy or send
│   ├── why.js              The words in the "Why this answer?" panel
│   ├── map-logic.js        Map colors, labels and counts
│   ├── live-forecast.js    Gets today's forecast in the browser
│   ├── data/               County outlines, storm replay, patient counts
│   └── fonts/              Archivo font and its license
│
├── src/                    Data, model and safety logic (Python)
│   ├── download.py         Downloads the raw outage readings
│   ├── events.py           Finds outages in the raw readings
│   ├── weather_bulk.py     Gets the weather around each outage, for the whole US
│   ├── weather.py          Weather rules, and our older way to get it
│   ├── merge_weather.py    Part of the older way
│   ├── model.py            Trains and tests the model for when an outage starts
│   ├── checkins.py         Works out what was known at each moment of an outage
│   ├── checkin_model.py    Trains and tests the storm check-in
│   ├── export_model.py     Saves the models so the web server can use it
│   ├── helper.py           Answers the web server's questions, one at a time
│   ├── live.py             Checks today's forecast and predicts
│   ├── storm_replay.py     Predictions for the March 2025 storm
│   ├── county_predictions.py  Writes the predictions file the pages read
│   ├── county_shapes.py    Builds the county outlines
│   ├── empower.py          Downloads the patient counts
│   ├── runway.py           Battery arithmetic
│   ├── runway_screen.py    Battery matching and the fixed warnings
│   ├── places.py           Nearest hospitals and the 211 helpline for each county
│   ├── plan.py             AI prompt, safety check and our own plans
│   ├── plan_rules.py       Dangerous advice the safety check rejects
│   ├── plan_words.txt      Words a plan may use, from our safe examples
│   └── plan_safety.py      Tries to break the safety check, and counts what gets through
│
├── data/
│   ├── devices.csv         Machines and batteries, with sources
│   ├── live_model.json     The trained model for when an outage starts
│   ├── checkin_model.json  The trained storm check-in
│   ├── plan-safety/        Dangerous and good example plans for testing the checks
│   └── processed/          Outage, weather and storm check-in tables
│
├── docs/
│   ├── results.md          Full test results, good and bad
│   ├── plan-safety.md      How many dangerous plans got past our checks
│   ├── data-notes.md       Problems found in the data
│   ├── data-pipeline.md    How to rebuild the data and model
│   └── screenshots/        Pictures used in this README
│
└── tests/                  Python and web page tests
```
