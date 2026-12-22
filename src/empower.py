"""How many people in each county rely on electricity-powered medical equipment (HHS emPOWER).

HHS emPOWER publishes, for every US county, how many Medicare beneficiaries use electricity-
dependent durable medical equipment (oxygen concentrators, ventilators, CPAP and the like).
It is de-identified and updated monthly. Medicare covers mostly people 65 and over, so the real
number of people on such equipment is higher: these counts are a floor, not a total.

This fetches one state's counties from the public emPOWER REST service, caches the raw answer in
data/cache/empower/, and writes public/data/empower_counts.json for the web map.

    python -m src.empower            # Michigan
    python -m src.empower --state 39 # another state, by its 2-digit FIPS code
    python -m src.empower --cached   # rebuild the output from the cache, no download
"""
import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from src.weather import SSL_CONTEXT, USER_AGENT

ROOT = Path(__file__).parent.parent
CACHE = ROOT / "data" / "cache" / "empower"
OUT = ROOT / "public" / "data" / "empower_counts.json"
LAYER = ("https://services2.arcgis.com/ZQ4jTQn6k7VPXEwO/arcgis/rest/services/"
         "HHS_emPOWER_REST_Service_Public/FeatureServer/2/query")
SOURCE = "HHS emPOWER Program, Medicare beneficiaries using electricity-dependent medical equipment"
SOURCE_URL = "https://empowerprogram.hhs.gov/empower-rest.html"
FIELDS = ["FIPS_Code", "County", "State", "Power_Dependent_Devices_DME", "Medicare_Benes"]


def fetch(state_fips):
    """The raw emPOWER answer for one state's counties."""
    params = {"where": f"State_FIPS_Code='{state_fips}'", "outFields": ",".join(FIELDS),
              "returnGeometry": "false", "orderByFields": "FIPS_Code", "f": "json"}
    req = urllib.request.Request(LAYER + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60, context=SSL_CONTEXT) as r:
        data = json.loads(r.read())
    if "error" in data:
        raise RuntimeError(f"emPOWER error: {data['error']}")
    if data.get("exceededTransferLimit"):
        raise RuntimeError("emPOWER sent only part of the counties; the query needs paging")
    return data


def counties(raw, state_fips):
    """One row per county: fips, name, people (electricity-dependent), medicare (all beneficiaries).
    A county whose count is missing is left out rather than shown as zero."""
    rows, seen = [], set()
    for f in raw["features"]:
        a = f["attributes"]
        fips, people, medicare = a["FIPS_Code"], a["Power_Dependent_Devices_DME"], a["Medicare_Benes"]
        if not (isinstance(fips, str) and len(fips) == 5 and fips.startswith(state_fips)):
            raise ValueError(f"unexpected county code {fips!r}")
        if fips in seen:
            raise ValueError(f"county {fips} appears twice")
        seen.add(fips)
        if not isinstance(people, int) or people < 0:
            continue
        if isinstance(medicare, int) and people > medicare:
            raise ValueError(f"county {fips} has more equipment users than Medicare beneficiaries")
        rows.append({"fips": fips, "name": a["County"], "people": people, "medicare": medicare})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", default="26", help="2-digit state FIPS code (default: 26, Michigan)")
    ap.add_argument("--cached", action="store_true", help="use the cached download, fetch nothing")
    args = ap.parse_args(argv)
    cache = CACHE / f"counties_{args.state}.json"
    if args.cached:
        raw = json.loads(cache.read_text())
    else:
        raw = fetch(args.state)
        cache.parent.mkdir(parents=True, exist_ok=True)
        raw["fetched_on"] = datetime.now(timezone.utc).date().isoformat()
        cache.write_text(json.dumps(raw))
    rows = counties(raw, args.state)
    OUT.write_text(json.dumps({"source": SOURCE, "source_url": SOURCE_URL,
                               "fetched_on": raw.get("fetched_on"), "counties": rows}, indent=1))
    print(f"Wrote {len(rows)} counties ({sum(r['people'] for r in rows):,} people) to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
