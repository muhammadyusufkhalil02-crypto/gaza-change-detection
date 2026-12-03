"""Poll the five Planet orders and download each as it completes."""
import os, re, json, time, requests
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
pat = re.compile(r'^\s*export\s+(?:PL_API_KEY|PLANET_API_KEY)\s*=\s*["\']?([^"\'\s#]+)')
k = os.environ.get("PL_API_KEY")
for p in ("~/.zshenv", "~/.zshrc", "~/.zprofile"):
    f = Path(p).expanduser()
    if f.is_file():
        for line in f.read_text(errors="ignore").splitlines():
            m = pat.match(line)
            if m and not m.group(1).lower().startswith("your"):
                k = m.group(1)
S = requests.Session(); S.auth = (k, "")

orders = json.load(open(ROOT/"outputs/orders.json"))
done, t0 = set(), time.time()
while len(done) < len(orders):
    for name, oid in orders.items():
        if name in done:
            continue
        r = S.get(f"https://api.planet.com/compute/ops/orders/v2/{oid}", timeout=90)
        if r.status_code != 200:
            continue
        j = r.json(); st = j["state"]
        if st == "success":
            out = ROOT/"data/raw"/name
            out.mkdir(parents=True, exist_ok=True)
            for link in j["_links"]["results"]:
                nm = link["name"].split("/")[-1]
                dst = out/nm
                if dst.exists() and dst.stat().st_size > 0:
                    continue
                with S.get(link["location"], stream=True, timeout=1800) as resp:
                    resp.raise_for_status()
                    with open(dst, "wb") as fh:
                        for chunk in resp.iter_content(1 << 20):
                            fh.write(chunk)
                print(f"  downloaded {name}/{nm} "
                      f"({dst.stat().st_size/1e6:.0f} MB)", flush=True)
            done.add(name)
            print(f"[{time.time()-t0:6.0f}s] {name}: DONE", flush=True)
        elif st in ("failed", "cancelled"):
            print(f"[{time.time()-t0:6.0f}s] {name}: {st.upper()} — "
                  f"{j.get('error_hints')}", flush=True)
            done.add(name)
        else:
            print(f"[{time.time()-t0:6.0f}s] {name}: {st}", flush=True)
    if len(done) < len(orders):
        time.sleep(60)
print("ALL ORDERS RESOLVED", flush=True)
