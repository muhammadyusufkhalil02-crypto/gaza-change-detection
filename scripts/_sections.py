# Sections 4-6, appended by build_notebook.py. md() and code() come from there.

md("""
---

# 4 · NDVI change

## What NDVI measures and what it does not

NDVI = (NIR − Red) / (NIR + Red). Healthy vegetation reflects strongly in the
near infrared and absorbs red light, so NDVI runs high for dense vegetation,
near zero for bare soil and concrete, and negative over water.

It is a **vegetation** index, so it is sensitive to the loss of orchards,
greenhouses and field crops. It is far less sensitive to building damage,
because rubble and intact concrete both have low NDVI. Section 5's
classification is what addresses the built-up environment; NDVI on its own
would badly understate damage in dense urban areas.

PSB.SD is an 8-band sensor. The band order is:

| # | Band | # | Band |
|---|---|---|---|
| 1 | Coastal Blue | 5 | Yellow |
| 2 | Blue | 6 | **Red** |
| 3 | Green I | 7 | Red Edge |
| 4 | Green | 8 | **NIR** |

so NDVI uses bands 6 and 8.
""")

code("""
import rasterio
from rasterio.merge import merge
from rasterio.mask import mask as rio_mask
import glob

DATES = {2022:"2022-03-28", 2023:"2023-03-18", 2024:"2024-03-30",
         2025:"2025-03-25", 2026:"2026-03-02"}
BASELINE = 2023          # last pre-war spring; 2022 is the control comparison
B_RED, B_NIR = 6, 8      # 1-indexed band numbers in the 8-band product

def mosaic_date(year):
    \"\"\"Mosaic every clipped scene for one date, applying the UDM2 clear mask.

    UDM2 band 1 is 'clear'. Pixels that are cloud, shadow, haze or snow are set
    to nodata so they neither enter the NDVI nor bias the mosaic.
    \"\"\"
    d = DATES[year]
    folder = RAW/f"gaza_{d}_8bsr"
    srs = sorted(glob.glob(str(folder/"**/*AnalyticMS_SR_8b_clip.tif"), recursive=True))
    if not srs:
        raise FileNotFoundError(f"no scenes found under {folder}")
    cleaned = []
    for s in srs:
        udm = s.replace("AnalyticMS_SR_8b_clip", "udm2_clip")
        with rasterio.open(s) as src:
            arr = src.read().astype("float32")
            prof = src.profile
            if Path(udm).exists():
                with rasterio.open(udm) as u:
                    clear = u.read(1).astype(bool)
                arr[:, ~clear] = np.nan
            arr[arr == 0] = np.nan           # 0 is nodata in the SR product
        prof.update(dtype="float32", nodata=np.nan, count=arr.shape[0])
        tmp = PROC/f"_tmp_{Path(s).stem}.tif"
        with rasterio.open(tmp, "w", **prof) as dst:
            dst.write(arr)
        cleaned.append(tmp)
    arrs = [rasterio.open(p) for p in cleaned]
    mos, tf = merge(arrs, method="first")
    prof = arrs[0].profile
    prof.update(height=mos.shape[1], width=mos.shape[2], transform=tf,
                count=mos.shape[0], dtype="float32", nodata=np.nan,
                compress="deflate")
    out = PROC/f"gaza_{year}_8bsr_mosaic.tif"
    with rasterio.open(out, "w", **prof) as dst:
        dst.write(mos)
    for a in arrs: a.close()
    for p in cleaned: p.unlink()
    return out

mosaics = {}
for y in DATES:
    p = PROC/f"gaza_{y}_8bsr_mosaic.tif"
    mosaics[y] = p if p.exists() else mosaic_date(y)
    with rasterio.open(mosaics[y]) as src:
        print(f"{y} ({DATES[y]}): {src.width} x {src.height} px, "
              f"{src.count} bands, {src.res[0]:.1f} m, CRS {src.crs}")
""")

md("""
### Reprojecting to a common grid

The mosaics come back on their own UTM grids, which can differ slightly in
origin and extent between dates. Change detection needs pixel-for-pixel
correspondence, so everything is resampled onto the 2023 baseline grid.

We also restrict the analysis to the **intersection of all five dates'
coverage**, so every pixel compared has been observed on every date. Without
this, apparent "change" at the edges would just be missing data — and recall
that 2023 covers 98.2% of the AOI rather than 100%.
""")
code("""
from rasterio.warp import reproject, Resampling

with rasterio.open(mosaics[BASELINE]) as ref:
    REF_PROF, REF_SHAPE = ref.profile.copy(), (ref.height, ref.width)
    REF_TF, REF_CRS = ref.transform, ref.crs

def on_ref_grid(path):
    with rasterio.open(path) as src:
        out = np.full((src.count, *REF_SHAPE), np.nan, "float32")
        reproject(src.read(), out, src_transform=src.transform, src_crs=src.crs,
                  dst_transform=REF_TF, dst_crs=REF_CRS,
                  src_nodata=np.nan, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
    return out

stack = {y: on_ref_grid(p) for y, p in mosaics.items()}

def ndvi(a):
    r, n = a[B_RED-1], a[B_NIR-1]
    with np.errstate(invalid="ignore", divide="ignore"):
        v = (n - r) / (n + r)
    return np.where(np.isfinite(v), v, np.nan).astype("float32")

NDVI = {y: ndvi(a) for y, a in stack.items()}
COMMON = np.all([np.isfinite(v) for v in NDVI.values()], axis=0)
print(f"common valid pixels: {COMMON.sum():,} "
      f"({COMMON.sum()*9/1e6:.1f} km² at 3 m)")
for y in DATES:
    print(f"  {y}: mean NDVI (common area) {np.nanmean(NDVI[y][COMMON]):+.3f}")
""")

md("""
### The control comparison

Before reading anything into the war years, we need to know how much NDVI
moves between two *ordinary* years. 2022 → 2023 are both pre-war and both the
same season, so whatever difference they show is the floor: sensor noise,
rainfall, planting choices, a two-week offset in acquisition date.

Any war-year change has to be read against that floor, not against zero.
""")
code("""
diff = {y: NDVI[y] - NDVI[BASELINE] for y in DATES if y != BASELINE}
ctrl = diff[2022][COMMON]
print(f"CONTROL  2022 vs 2023 (both pre-war)")
print(f"   mean {np.nanmean(ctrl):+.4f}   SD {np.nanstd(ctrl):.4f}")
print(f"   95% of ordinary variation falls within "
      f"{np.nanpercentile(ctrl,2.5):+.3f} to {np.nanpercentile(ctrl,97.5):+.3f}\\n")
LO, HI = np.nanpercentile(ctrl, [2.5, 97.5])
for y in (2024, 2025, 2026):
    v = diff[y][COMMON]
    beyond = 100*np.mean(v < LO)
    print(f"WAR      {y} vs {BASELINE}: mean {np.nanmean(v):+.4f}   "
          f"{beyond:5.1f}% of pixels below the control's 2.5th percentile")
""")

code("""
fig, ax = plt.subplots(1, 4, figsize=(20, 5.4))
vmax = 0.5
for a, y in zip(ax, (2022, 2024, 2025, 2026)):
    d = np.where(COMMON, diff[y], np.nan)
    im = a.imshow(d, cmap="RdYlGn", vmin=-vmax, vmax=vmax)
    tag = "CONTROL (pre-war)" if y == 2022 else "war"
    a.set_title(f"{y} − {BASELINE}   [{tag}]\\nmean {np.nanmean(diff[y][COMMON]):+.3f}",
                fontsize=11)
    a.axis("off")
fig.colorbar(im, ax=ax, fraction=0.02, label="ΔNDVI")
fig.suptitle("NDVI change against the 2023 pre-war baseline, March imagery throughout",
             fontsize=13)
fig.savefig(FIG/"ndvi_change.png", dpi=140, bbox_inches="tight")
plt.show()
""")

md("""
### Vegetation loss by governorate

Zonal statistics against the five governorate polygons. We report the mean
ΔNDVI and, more usefully, the **share of each governorate's pixels that fell
below the control's 2.5th percentile** — that is, changed by more than
ordinary year-to-year variation would explain.
""")
code("""
from rasterio.features import geometry_mask

gov_m = gov.to_crs(REF_CRS)
rows = []
for _, g in gov_m.iterrows():
    inside = ~geometry_mask([g.geometry], REF_SHAPE, REF_TF, invert=False)
    sel = inside & COMMON
    if sel.sum() == 0:
        continue
    rec = {"governorate": g.shapeName, "km2": round(sel.sum()*9/1e6, 1)}
    for y in (2022, 2024, 2025, 2026):
        v = diff[y][sel]
        rec[f"d{y}"] = round(float(np.nanmean(v)), 3)
        rec[f"loss{y}_%"] = round(100*float(np.mean(v < LO)), 1)
    rows.append(rec)
zs = pd.DataFrame(rows)
print("mean ΔNDVI vs 2023, and % of pixels beyond ordinary variation\\n")
print(zs.to_string(index=False))
zs.to_csv(OUT/"ndvi_by_governorate.csv", index=False)
""")

md("""
---

# 5 · Unsupervised land classification

k-means on the eight spectral bands plus NDVI, fitted once on a sample pooled
across all five dates so the cluster definitions are identical for every year.
Fitting separately per year would give clusters that mean different things on
each date, and the transition matrix would be meaningless.

**Cluster labels are inferred, not validated.** We assign names by inspecting
each cluster's mean spectrum, which is a judgement call. With no ground truth
in Gaza the labels should be read as "spectrally resembles built-up", not
"is built-up". The transition *matrix* is more robust than the labels, since it
describes movement between spectral classes whatever we choose to call them.
""")
code("""
from sklearn.cluster import MiniBatchKMeans
from sklearn.preprocessing import StandardScaler

K = 5
BANDS = ["CoastalBlue","Blue","GreenI","Green","Yellow","Red","RedEdge","NIR"]

def features(y):
    f = np.concatenate([stack[y], NDVI[y][None]], axis=0)
    return f.reshape(f.shape[0], -1).T              # pixels x 9

rng = np.random.default_rng(42)
idx = np.flatnonzero(COMMON.ravel())
samp = rng.choice(idx, size=min(200_000, idx.size), replace=False)
train = np.vstack([features(y)[samp] for y in DATES])
train = train[np.isfinite(train).all(axis=1)]

scaler = StandardScaler().fit(train)
km = MiniBatchKMeans(K, random_state=42, n_init=10, batch_size=10_000).fit(
        scaler.transform(train))
print(f"fitted on {len(train):,} pixel-samples pooled across {len(DATES)} dates")

centres = pd.DataFrame(scaler.inverse_transform(km.cluster_centers_),
                       columns=BANDS+["NDVI"]).round(0)
centres["NDVI"] = (centres["NDVI"]/1).round(3)
print("\\ncluster centres (surface reflectance, NDVI last):")
print(centres.to_string())
""")

code("""
# label clusters from their spectra: NDVI separates vegetation, overall
# brightness separates bare/rubble from built-up, NIR-low + dark marks water
lab = {}
for i, r in centres.iterrows():
    bright = r[BANDS].mean()
    if r.NDVI > 0.35:                      lab[i] = "vegetation"
    elif r.NDVI < 0.02 and r.NIR < 1500:   lab[i] = "water"
    elif bright > centres[BANDS].mean(axis=1).median(): lab[i] = "bare / rubble"
    else:                                  lab[i] = "built-up"
# disambiguate duplicates so each cluster keeps a distinct name
seen = {}
for i in lab:
    n = lab[i]; seen[n] = seen.get(n, 0)+1
    if seen[n] > 1: lab[i] = f"{n} {seen[n]}"
print({i: lab[i] for i in sorted(lab)})

CLS = {}
for y in DATES:
    f = features(y); ok = np.isfinite(f).all(axis=1)
    c = np.full(f.shape[0], -1, "int8")
    c[ok] = km.predict(scaler.transform(f[ok]))
    CLS[y] = c.reshape(REF_SHAPE)

area = pd.DataFrame({y: pd.Series(CLS[y][COMMON]).value_counts()*9/1e6
                     for y in DATES}).fillna(0).round(1)
area.index = [lab[i] for i in area.index]
print("\\nclass area (km²) by date:")
print(area.sort_index().to_string())
""")

md("""
### Class transitions

The matrix below reads row → column: what each 2023 class had become by the
given year. The diagonal is stability; off-diagonal cells are change.
""")
code("""
def transitions(y0, y1):
    a, b = CLS[y0][COMMON], CLS[y1][COMMON]
    ok = (a >= 0) & (b >= 0)
    t = pd.crosstab(pd.Series(a[ok], name=f"{y0}"),
                    pd.Series(b[ok], name=f"{y1}"))
    t.index = [lab[i] for i in t.index]; t.columns = [lab[i] for i in t.columns]
    return (t*9/1e6).round(1)

for y in (2022, 2024, 2026):
    tag = "CONTROL" if y == 2022 else "war"
    print(f"\\n=== {BASELINE} -> {y} ({tag}) — km² ===")
    print(transitions(BASELINE, y).to_string())
""")

md("""
---

# 6 · Integrating external data

Three further sources, each independent of Planet:

1. **UNOSAT** building damage assessments for Gaza — the UN satellite centre's
   own analysis, released through HDX. This is the closest thing to a
   reference dataset, and lets us ask whether our spectral change coincides
   with independently assessed damage.
2. **OCHA / HDX** administrative and infrastructure layers.
3. **OpenStreetMap** buildings, roads, hospitals and schools, via the Overpass
   API, to characterise what sits under the changed pixels.

Note the direction of the comparison: UNOSAT assesses *buildings*, which NDVI
barely sees. The interesting question is where the two agree and where they
diverge — agriculture lost without building damage, or building damage with no
NDVI signature.
""")
code("""
# HDX dataset search — the API, so the notebook stays reproducible
HDX = "https://data.humdata.org/api/3/action/package_search"
r = requests.get(HDX, params={"q":"gaza damage unosat", "rows":10}, timeout=90)
if r.status_code == 200:
    for d in r.json()["result"]["results"][:10]:
        fmts = sorted({res.get("format","?") for res in d.get("resources",[])})
        print(f"- {d['title'][:80]}\\n    {d['name']}  formats={fmts}")
else:
    print("HDX search failed:", r.status_code)
""")

md("""
*(The OSM and UNOSAT ingest cells are written once the search above confirms
the exact resource names — they change between releases, so hard-coding a URL
would break the notebook for your partner.)*
""")
