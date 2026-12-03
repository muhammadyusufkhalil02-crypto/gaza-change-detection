"""Mosaic each date and compute NDVI on a common grid.

Memory note: the AOI bbox at 3 m is ~150M pixels, so holding all 8 bands for
five dates at once would need ~25 GB. NDVI is computed per scene first and
only the single-band result is mosaicked.
"""
import glob, json, warnings
from pathlib import Path
import numpy as np, rasterio
from rasterio.merge import merge
from rasterio.warp import reproject, Resampling
warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
RAW, PROC = ROOT/"data/raw", ROOT/"data/processed"
PROC.mkdir(parents=True, exist_ok=True)
DATES = {2022:"2022-03-28", 2023:"2023-03-18", 2024:"2024-03-30",
         2025:"2025-03-25", 2026:"2026-03-02"}
B_RED, B_NIR = 6, 8           # 1-indexed in the 8-band SuperDove product

def ndvi_mosaic(year):
    out = PROC/f"ndvi_{year}.tif"
    if out.exists(): return out
    d = DATES[year]
    srs = sorted(glob.glob(str(RAW/f"gaza_{d}_8bsr/**/*AnalyticMS_SR_8b_clip.tif"),
                           recursive=True))
    assert srs, f"no scenes for {year}"
    parts = []
    for s in srs:
        udm = s.replace("AnalyticMS_SR_8b", "udm2")
        with rasterio.open(s) as src:
            red = src.read(B_RED).astype("float32")
            nir = src.read(B_NIR).astype("float32")
            prof = src.profile
        red[red == 0] = np.nan; nir[nir == 0] = np.nan
        if Path(udm).exists():
            with rasterio.open(udm) as u:
                clear = u.read(1).astype(bool)   # UDM2 band 1 = clear
            red[~clear] = np.nan; nir[~clear] = np.nan
        with np.errstate(invalid="ignore", divide="ignore"):
            v = (nir - red) / (nir + red)
        v = np.where(np.isfinite(v), v, np.nan).astype("float32")
        prof.update(count=1, dtype="float32", nodata=np.nan, compress="deflate")
        p = PROC/f"_tmp_{year}_{Path(s).stem}.tif"
        with rasterio.open(p, "w", **prof) as dst: dst.write(v, 1)
        parts.append(p)
    srcs = [rasterio.open(p) for p in parts]
    mos, tf = merge(srcs, method="first", nodata=np.nan)
    prof = srcs[0].profile
    prof.update(height=mos.shape[1], width=mos.shape[2], transform=tf,
                count=1, dtype="float32", nodata=np.nan, compress="deflate")
    with rasterio.open(out, "w", **prof) as dst: dst.write(mos[0], 1)
    for s in srcs: s.close()
    for p in parts: p.unlink()
    print(f"  {year}: {len(srs)} scenes -> {mos.shape[2]}x{mos.shape[1]} px", flush=True)
    return out

print("mosaicking NDVI per date")
paths = {y: ndvi_mosaic(y) for y in DATES}

# resample everything onto the 2023 baseline grid
BASE = 2023
with rasterio.open(paths[BASE]) as ref:
    PROF, SHAPE, TF, CRS = ref.profile.copy(), (ref.height, ref.width), ref.transform, ref.crs
print(f"\nreference grid ({BASE}): {SHAPE[1]} x {SHAPE[0]} px, {CRS}")

N = {}
for y, p in paths.items():
    with rasterio.open(p) as src:
        if (src.height, src.width) == SHAPE and src.transform == TF:
            N[y] = src.read(1)
        else:
            a = np.full(SHAPE, np.nan, "float32")
            reproject(src.read(1), a, src_transform=src.transform, src_crs=src.crs,
                      dst_transform=TF, dst_crs=CRS, src_nodata=np.nan,
                      dst_nodata=np.nan, resampling=Resampling.bilinear)
            N[y] = a
COMMON = np.all([np.isfinite(v) for v in N.values()], axis=0)
print(f"common valid pixels: {COMMON.sum():,} ({COMMON.sum()*9/1e6:.1f} km²)")
np.savez_compressed(PROC/"ndvi_stack.npz", common=COMMON,
                    **{f"n{y}": N[y] for y in N})
with rasterio.open(PROC/"grid_ref.tif", "w", **PROF) as dst:
    dst.write(N[BASE], 1)
print("wrote data/processed/ndvi_stack.npz")
for y in DATES:
    print(f"  {y} mean NDVI (common area): {np.nanmean(N[y][COMMON]):+.4f}")
