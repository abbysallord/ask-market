"""Look for missing symbols, gaps and impossible prices in the downloaded data."""
import numpy as np

from ask_market import data

ref = data.load(data.INDEX)
missing, holes, impossible, jumps, stale = [], [], [], [], []
for s in data.EXTRA + list(data.members()):
    try:
        p = data.load(s)
    except data.DataError:
        missing.append(s)
        continue
    gone = np.setdiff1d(ref.days[ref.days >= p.days[0]], p.days)
    if len(gone) > 5:
        holes.append((s, len(gone), str(gone[0]), str(gone[-1])))
    if ((p.l > np.minimum(p.o, p.c) + 0.011) | (p.h < np.maximum(p.o, p.c) - 0.011) | (p.l <= 0)).any():
        impossible.append(s)
    with np.errstate(all="ignore"):
        r = np.nan_to_num(p.c[1:] / p.c[:-1] - 1, posinf=9)
    jumps += [(round(float(r[i]) * 100), s, str(p.days[i + 1])) for i in np.flatnonzero((r < -0.35) | (r > 0.5))]
    if p.days[-1] != ref.days[-1]:
        stale.append((s, str(p.days[-1])))
print("missing", missing)
print("over 5 days missing", len(holes), sorted(holes, key=lambda h: -h[1])[:25])
print("impossible bars", impossible)
print("huge one-day moves", len(jumps), sorted(jumps)[:40], sorted(jumps)[-15:])
print("not current", stale)
print("full 10 years", sum(data.load(s).days[0] <= ref.days[5] for s in data.members() if s not in missing))
