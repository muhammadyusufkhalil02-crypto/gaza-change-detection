"""Mosaic all 8 bands per date, written to disk as compressed GeoTIFFs.

Held in memory this would be ~5 GB per date, so each is built and written
one at a time and read back in windows for classification.
"""
import glob, warnings
from pathlib import Path
import numpy as np, rasterio
from rasterio.merge import merge
warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
RAW, PROC = ROOT/"data/raw", ROOT/"data/processed"
DATES = {2022:"2022-03-28", 2023:"2023-03-18", 2024:"2024-03-30",
         2025:"2025-03-25", 2026:"2026-03-02"}

for y, d in DATES.items():
    out = PROC/f"bands_{y}.tif"
    if out.exists():
        print(f"{y}: exists", flush=True); continue
    srs = sorted(glob.glob(str(RAW/f"gaza_{d}_8bsr/**/*AnalyticMS_SR_8b_clip.tif"),
                           recursive=True))
    parts = []
    for s in srs:
        udm = s.replace("AnalyticMS_SR_8b", "udm2")
        with rasterio.open(s) as src:
            a = src.read().astype("float32"); prof = src.profile
        a[a == 0] = np.nan
        if Path(udm).exists():
            with rasterio.open(udm) as u:
                clear = u.read(1).astype(bool)
            a[:, ~clear] = np.nan
        prof.update(dtype="float32", nodata=np.nan, count=a.shape[0],
                    compress="deflate")
        p = PROC/f"_b_{y}_{Path(s).stem}.tif"
        with rasterio.open(p, "w", **prof) as dst: dst.write(a)
        parts.append(p)
    srcs = [rasterio.open(p) for p in parts]
    mos, tf = merge(srcs, method="first", nodata=np.nan)
    prof = srcs[0].profile
    prof.update(height=mos.shape[1], width=mos.shape[2], transform=tf,
                count=8, dtype="float32", nodata=np.nan, compress="deflate",
                tiled=True, blockxsize=512, blockysize=512)
    with rasterio.open(out, "w", **prof) as dst: dst.write(mos)
    for s in srcs: s.close()
    for p in parts: p.unlink()
    print(f"{y}: {mos.shape[2]}x{mos.shape[1]} x8 -> {out.stat().st_size/1e9:.2f} GB",
          flush=True)
print("DONE", flush=True)
