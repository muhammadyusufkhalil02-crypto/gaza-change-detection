"""Generates notebooks/01_gaza_change_detection.ipynb.

Kept as a generator so the notebook can be rebuilt reproducibly, but the
notebook is the artefact you read and run — it imports nothing from here.
"""
import json, pathlib

C = []
def md(s):   C.append({"cell_type":"markdown","metadata":{},"source":s.strip().split("\n")})
def code(s): C.append({"cell_type":"code","metadata":{},"execution_count":None,
                       "outputs":[],"source":s.strip("\n").split("\n")})

md("""
# Measuring physical change in Gaza with PlanetScope imagery

**MUSA 5500 final project** · Muhammad Yusuf Khalil

## Research question

How has the physical surface of the Gaza Strip changed since October 2023,
compared with a pre-war baseline, and what kinds of land — agricultural,
built-up, bare — were affected?

## Why this needs satellite imagery

Ground survey in Gaza is impossible. Damage assessment there is done almost
entirely by remote sensing: UNOSAT's assessments, which we bring in later as an
independent comparison, use exactly this approach. PlanetScope adds near-daily
3 m imagery, which is finer and more frequent than the Sentinel-2 (10 m,
5-day) that most open analyses rely on.

## Analysis order

1. **NDVI change** — vegetation loss against a pre-war baseline, by governorate
2. **Unsupervised classification** — k-means on spectral bands + NDVI, then
   class-transition matrices between dates
3. **Zonal statistics with external data** — UNOSAT damage, OCHA/HDX, OSM, to
   characterise *what* was destroyed

## Course requirements this satisfies

| Requirement | Where |
|---|---|
| Data via API, not download | Planet Data + Orders API; geoBoundaries API |
| 3+ sources | Planet, geoBoundaries, UNOSAT, OCHA/HDX, OSM |
| Complex geospatial analysis | zonal stats, transition matrices, overlays |
| scikit-learn clustering | k-means, §3 |
| Raster analysis | rasterio / rasterstats / xarray throughout |
| Interactive visualisation | folium maps |

Six of the nine; three are required for a two-person group.

## A note on terminology

Section headings and figure captions use descriptive physical language —
"vegetation loss", "surface change", "built-up class transition" — because
that is what the imagery measures. Interpretation belongs in the write-up,
where it can be attributed to sources. Keeping the two separate makes the
analysis harder to dismiss, not weaker.
""")

md("## 0 · Setup")
code("""
import os, json, time, warnings
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd
import geopandas as gpd
import requests
import matplotlib.pyplot as plt

warnings.filterwarnings("ignore", category=UserWarning)
pd.set_option("display.width", 160)
pd.set_option("display.max_columns", 50)

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
RAW, PROC, EXT = ROOT/"data/raw", ROOT/"data/processed", ROOT/"data/external"
OUT, FIG = ROOT/"outputs", ROOT/"outputs/figures"
for d in (RAW, PROC, EXT, OUT, FIG): d.mkdir(parents=True, exist_ok=True)

CRS_M = "EPSG:32636"      # UTM 36N — Gaza. All area/distance work happens here.
print("project root:", ROOT)
""")

md("""
## 1 · Area of interest

Boundaries come from **geoBoundaries** (gbOpen, Palestine ADM2) via their API.
The five Gaza governorates are North Gaza, Gaza, Deir al-Balah, Khan Yunis and
Rafah.

A note on why we fetch rather than download by hand: the course asks for data
collected "through a means more sophisticated than downloading", and it also
makes the notebook re-runnable on your partner's machine with no shared files.
""")
code("""
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
GOVS = ["North Gaza", "Gaza", "Deir Al Balah", "Khan Yunis", "Rafah"]

gov_path = EXT/"gaza_governorates.geojson"
if not gov_path.exists():
    meta = requests.get("https://www.geoboundaries.org/api/current/gbOpen/PSE/ADM2/",
                        headers=UA, timeout=60).json()
    import io
    allpse = gpd.read_file(io.BytesIO(
        requests.get(meta["gjDownloadURL"], headers=UA, timeout=120).content))
    gov = allpse[allpse.shapeName.isin(GOVS)].copy()
    gov.to_file(gov_path, driver="GeoJSON")

gov = gpd.read_file(gov_path)
gov["shapeName"] = pd.Categorical(gov.shapeName, categories=GOVS, ordered=True)
gov = gov.sort_values("shapeName").reset_index(drop=True)
gov["area_km2"] = (gov.to_crs(CRS_M).area/1e6).round(1)

# dissolved AOI with a 500 m buffer, used for the imagery search
aoi = gpd.GeoDataFrame(geometry=[gov.to_crs(CRS_M).union_all().buffer(500)],
                       crs=CRS_M).to_crs(4326)
aoi.to_file(EXT/"gaza_aoi.geojson", driver="GeoJSON")

print(gov[["shapeName","area_km2"]].to_string(index=False))
print(f"\\ntotal {gov.area_km2.sum():.0f} km²   (published area of the Gaza Strip: 365 km²)")
""")

code("""
import folium
c = gov.to_crs(4326).union_all().centroid
m = folium.Map([c.y, c.x], zoom_start=10, tiles="CartoDB positron")
folium.GeoJson(gov.to_crs(4326),
    style_function=lambda f: {"fillColor":"#4a7a9b","color":"#22302a",
                              "weight":1.5,"fillOpacity":0.25},
    tooltip=folium.GeoJsonTooltip(["shapeName","area_km2"],
                                  aliases=["Governorate","km²"])).add_to(m)
m
""")

md("""
## 2 · Planet imagery search

### Authentication

The API key lives in the `PL_API_KEY` environment variable. It is never
written into this notebook, printed, or committed — `.gitignore` excludes
`.env` and any file matching `*api_key*`.

If the cell below fails, set the key in your shell profile and restart Jupyter:

```bash
export PL_API_KEY="your-key-here"
```
""")
code("""
PL_KEY = os.environ.get("PL_API_KEY")
if not PL_KEY:
    # fall back to the shell profile, so the notebook works in a fresh kernel
    import re
    pat = re.compile(r'^\\s*export\\s+(?:PL_API_KEY|PLANET_API_KEY)\\s*=\\s*["\\']?([^"\\'\\s#]+)')
    for p in ("~/.zshenv", "~/.zshrc", "~/.zprofile", "~/.bash_profile"):
        f = Path(p).expanduser()
        if f.is_file():
            for line in f.read_text(errors="ignore").splitlines():
                mm = pat.match(line)
                if mm and not mm.group(1).lower().startswith("your"):
                    PL_KEY = mm.group(1)
assert PL_KEY, "PL_API_KEY not set — see the markdown cell above"

S = requests.Session()
S.auth = (PL_KEY, "")
S.headers.update({"Content-Type": "application/json"})
print("authenticated:", S.get("https://api.planet.com/data/v1/").status_code == 200)
""")

md("""
### Choosing comparison dates

Two things constrain the choice.

**Season must be held constant.** Gaza has a Mediterranean climate — wet
winters, dry summers — so NDVI swings hugely through the year. Comparing March
against September would measure phenology, not war. Every date must come from
the same window.

**The window must be cloud-free and capture vegetation.** Winter is cloudy;
late summer is bare. Spring is the compromise, and also when the agricultural
season peaks.

**The baseline design matters more than people expect.** Rather than a single
pre-war year, we take *two*: 2022 and 2023. The war began on 7 October 2023, so
a spring-2023 image is still pre-war. That gives us a **2022 → 2023 comparison
of two undisturbed years**, which measures how much NDVI naturally varies
between years from rainfall, planting decisions and sensor differences. Any
2023 → 2024 change then has to be read against that yardstick rather than
against zero.

The cell below counts available scenes per month per year, so the window is
picked from the data instead of assumed.
""")
code("""
aoi_geom = json.loads(aoi.to_json())["features"][0]["geometry"]

def scene_count(start, end, cloud=0.10, item="PSScene"):
    body = {"item_types":[item], "interval":"month", "filter":{"type":"AndFilter","config":[
        {"type":"GeometryFilter","field_name":"geometry","config":aoi_geom},
        {"type":"DateRangeFilter","field_name":"acquired",
         "config":{"gte":f"{start}T00:00:00Z","lte":f"{end}T23:59:59Z"}},
        {"type":"RangeFilter","field_name":"cloud_cover","config":{"lte":cloud}}]}}
    r = S.post("https://api.planet.com/data/v1/stats", json=body, timeout=90)
    r.raise_for_status()
    return {b["start_time"][:7]: b["count"] for b in r.json()["buckets"]}

rows = {}
for y in (2022, 2023, 2024, 2025, 2026):
    rows[y] = scene_count(f"{y}-01-01", f"{y}-12-31")
tab = pd.DataFrame(rows).T.fillna(0).astype(int)
tab.columns = [c[5:] for c in tab.columns]
tab = tab.reindex(sorted(tab.columns), axis=1)
print("PlanetScope scenes over the Gaza AOI, cloud cover <10%, by month:\\n")
print(tab.to_string())
""")

md("""
### Candidate scenes for the chosen window

Once the window is fixed, we list the individual scenes. What matters per date:

- **cloud cover** — low
- **coverage** — the AOI is 33 × 41 km and a PlanetScope scene is roughly
  24 × 8 km, so a single date needs several scenes mosaicked
- **instrument** — PlanetScope has flown three sensor generations (PS2,
  PS2.SD, PSB.SD). They have different band passes, so mixing them across dates
  introduces a difference that is not on the ground. We record it and check.
""")
code("""
def search(start, end, cloud=0.10, limit=500):
    body = {"item_types":["PSScene"], "filter":{"type":"AndFilter","config":[
        {"type":"GeometryFilter","field_name":"geometry","config":aoi_geom},
        {"type":"DateRangeFilter","field_name":"acquired",
         "config":{"gte":f"{start}T00:00:00Z","lte":f"{end}T23:59:59Z"}},
        {"type":"RangeFilter","field_name":"cloud_cover","config":{"lte":cloud}}]}}
    url, feats = "https://api.planet.com/data/v1/quick-search", []
    r = S.post(url, json=body, params={"_page_size":250}, timeout=120); r.raise_for_status()
    while True:
        j = r.json(); feats += j["features"]
        nxt = j["_links"].get("_next")
        if not nxt or len(feats) >= limit: break
        r = S.get(nxt, timeout=120); r.raise_for_status()
    out = pd.DataFrame([{
        "id": f["id"], "date": f["properties"]["acquired"][:10],
        "cloud": f["properties"]["cloud_cover"],
        "instrument": f["properties"].get("instrument"),
        "quality": f["properties"].get("quality_category"),
        "assets": ",".join(f["properties"].get("publishing_stage","") and [] or []),
    } for f in feats])
    return out, feats

print("Set WINDOW below once you've read the monthly table, then re-run.")
WINDOW = ("03-15", "05-15")     # spring, provisional
for y in (2022, 2023, 2024, 2025, 2026):
    df, _ = search(f"{y}-{WINDOW[0]}", f"{y}-{WINDOW[1]}")
    if df.empty:
        print(f"{y}: no scenes"); continue
    byday = df.groupby("date").agg(n=("id","size"), cloud=("cloud","mean")).sort_values("n",
                                                                        ascending=False)
    best = byday.head(3)
    print(f"\\n{y}: {len(df)} scenes over {df.date.nunique()} days | "
          f"instruments: {sorted(df.instrument.dropna().unique())}")
    print(best.to_string())
""")

md("""
## 3 · Quota check before ordering

**Nothing is ordered above this line.** Every cell so far is search and
metadata, which is free.

Planet charges against the subscription by the area downloaded, not by scene
count, and overlapping scenes in a mosaic each bill their own footprint. In
earlier work the realised cost ran to roughly **1.7× the AOI area** per date
because of strip sidelap.

The estimate below is rough on purpose. Check it against the real quota
endpoint before committing.
""")
code("""
def quota():
    r = S.get("https://api.planet.com/auth/v1/experimental/public/my/subscriptions",
              timeout=60)
    if r.status_code != 200:
        return None
    out = []
    for s in r.json():
        q = s.get("quota_sqkm"); u = s.get("quota_used")
        if q is None: continue
        out.append({"plan": s.get("plan",{}).get("name","?"),
                    "quota_km2": q, "used_km2": round(u or 0, 1),
                    "remaining_km2": round(q - (u or 0), 1)})
    return pd.DataFrame(out)

q = quota()
print(q.to_string(index=False) if q is not None and len(q) else "quota endpoint unavailable")

AOI_KM2 = float(aoi.to_crs(CRS_M).area.iloc[0]/1e6)
N_DATES = 5
print(f"\\nAOI {AOI_KM2:.0f} km² × {N_DATES} dates × ~1.7 sidelap factor"
      f"  ≈ {AOI_KM2*N_DATES*1.7:,.0f} km² estimated")
""")

md("""
---

## STOP — approval gate

Review the monthly availability table, the candidate dates and the quota
estimate above before running anything below this point. Ordering is the first
step that spends quota, and it cannot be undone.

Everything below is written but not run.

---

## 4 · NDVI  *(next)*
## 5 · Unsupervised classification  *(next)*
## 6 · Zonal statistics with external data  *(next)*
""")

exec(open(pathlib.Path(__file__).resolve().parent/"_sections.py").read())

nb = {"cells": C, "metadata": {
        "kernelspec": {"display_name":"Python 3","language":"python","name":"python3"},
        "language_info": {"name":"python","version":"3.12"}},
      "nbformat": 4, "nbformat_minor": 5}

p = pathlib.Path(__file__).resolve().parent.parent/"notebooks/01_gaza_change_detection.ipynb"
p.write_text(json.dumps(nb, indent=1))
print("wrote", p, f"({len(C)} cells)")
