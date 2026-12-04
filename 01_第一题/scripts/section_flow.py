"""Decide whether a short heading starts a new two-column section."""
from statistics import median


def short_headings(lines, width, tables):
    body = [r for r in lines if r["role"] == "body"]
    sizes = [span["size"] for r in body for span in r.get("spans", ())]
    if not sizes:
        return []
    normal = median(sizes)
    left = [r["bbox"] for r in body if r["bbox"][2] < width * .55]
    right = [r["bbox"] for r in body if r["bbox"][0] > width * .48]
    result = []
    for r in lines:
        x0, top, x1, bottom = r["bbox"]
        if (r["role"] not in {"heading", "heading_candidate"} or x0 > width * .28 or x1 > width * .49
                or max((s["size"] for s in r.get("spans", ())), default=0) < normal * 1.16):
            continue
        if any(a <= x0 <= c and b <= top <= d for t in tables if "bbox" in t for a,b,c,d in [t["bbox"]]):
            continue
        if any(a[3] > top - .85 * normal and a[1] < bottom + .85 * normal for a in right):
            continue
        before = [[a[3] for a in side if a[3] <= top] for side in (left, right)]
        after = [sum(a[1] >= bottom for a in side) for side in (left, right)]
        if min(map(len, before)) < 2:
            continue
        ends = [max(side) for side in before]
        balanced = abs(ends[0] - ends[1]) <= normal and top - max(ends) >= 1.6 * normal
        if min(after) >= 2 or (after[0] and not after[1] and balanced):
            result.append(r)
    return sorted(result, key=lambda row: (row['bbox'][1], row['bbox'][0]))


