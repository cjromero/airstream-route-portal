#!/usr/bin/env python3
"""
Standardized modular builder & validator for the Airstream Route Comparison Portal.

Reads:
  - portal_data/portal_template.html  (base portal with injection markers)
  - portal_data/custom_stops.json     (modular custom stops: stop + backups + review + media + label)
  - portal_data/custom_corridors.json (highway polyline corridors for custom legs)
  - portal_data/custom_routes.json    (custom routes like S1, S2, S3...)

Writes:
  - index.html
  - camping_route_portal.html (exact mirror)

Usage:
  python3 scripts/build_portal.py              # validate & build
  python3 scripts/build_portal.py --verify     # validate, build & run headless Chrome check
"""
import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DATA_DIR = os.path.join(ROOT, 'portal_data')

# Fallback hex palette automatically assigned if a custom route omits "color"
FALLBACK_PALETTE = [
    '#e07a5f', '#0e7490', '#9333ea', '#059669', '#d97706',
    '#be123c', '#2563eb', '#4d7c0f', '#0369a1', '#b45309'
]

# July 2027 Rocky Mountaineer Eastbound "First Passage to the West" (Van -> Kamloops -> Banff)
RM_EASTBOUND_DAYS = {0, 1, 4}  # Monday=0, Tuesday=1, Friday=4


def haversine_miles(lat1, lng1, lat2, lng2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def calc_leg_h2h(leg, is_home=False):
    tow = leg['carHrs'] * 1.18
    fuel = (leg['miles'] // 175) * (20 / 60)
    teardown = 50 / 60
    setup = 0.0 if is_home else 60 / 60
    dump = (35 / 60) if leg.get('needsDump') else 0.0
    meals = 1.5
    delay = leg.get('delayHrs', 0.0)
    return tow + fuel + teardown + setup + dump + meals + delay


def load_json(name):
    p = os.path.join(DATA_DIR, name)
    with open(p, 'r', encoding='utf-8') as f:
        return json.load(f)


def extract_base_ids(tpl):
    """Extract existing stop IDs and corridor keys from the base template."""
    # Base STOPS keys
    s_start = tpl.index('const STOPS = {')
    s_end = tpl.index('/*__CUSTOM_STOPS__*/', s_start)
    base_stops = set(re.findall(r'^    ([a-z0-9_]+):\s*\{', tpl[s_start:s_end], re.M))

    # Base HIGHWAY_VIAS keys
    c_start = tpl.index('const HIGHWAY_VIAS = {')
    c_end = tpl.index('\n  };', c_start)
    base_corrs = set(re.findall(r"'([a-z0-9_]+\|[a-z0-9_]+)'\s*:", tpl[c_start:c_end]))
    return base_stops, base_corrs


def validate_all(tpl, custom_stops, custom_corridors, custom_routes):
    errors = []
    warnings = []
    base_stops, base_corrs = extract_base_ids(tpl)
    all_stops = base_stops | set(custom_stops.keys())
    all_corrs = base_corrs | set(custom_corridors.keys())

    # 1. Validate custom stops
    for sid, entry in custom_stops.items():
        st = entry.get('stop', {})
        if st.get('id') != sid:
            errors.append(f"custom_stops[{sid}]: stop.id '{st.get('id')}' != '{sid}'")
        for req in ('name', 'short', 'state', 'lat', 'lng', 'category', 'cgName', 'hookups'):
            if req not in st:
                errors.append(f"custom_stops[{sid}]: missing stop.{req}")
        bks = entry.get('backups', [])
        if len(bks) < 2:
            errors.append(f"custom_stops[{sid}]: requires at least 2 backup campgrounds (found {len(bks)})")
        for bk in bks:
            d = haversine_miles(st['lat'], st['lng'], bk['lat'], bk['lng'])
            if d < 0.1 or d > 90:
                errors.append(f"custom_stops[{sid}]: backup '{bk['name']}' is {d:.1f} mi away (must be 0.1–90 mi)")
        if 'review' not in entry or 'rating' not in entry['review']:
            errors.append(f"custom_stops[{sid}]: missing review.rating")
        if 'media' not in entry or 'img' not in entry['media']:
            errors.append(f"custom_stops[{sid}]: missing media.img")

    # 2. Validate custom corridors
    for key, pts in custom_corridors.items():
        if '|' not in key:
            errors.append(f"custom_corridors[{key}]: key must be 'from_id|to_id'")
        if not isinstance(pts, list) or len(pts) < 3:
            errors.append(f"custom_corridors[{key}]: must have >= 3 [lat, lng] waypoints")

    # 3. Validate custom routes
    seen_ids = set()
    for idx, r in enumerate(custom_routes):
        rid = r.get('id', f'<missing-{idx}>')
        if rid in seen_ids:
            errors.append(f"Duplicate custom route id: {rid}")
        seen_ids.add(rid)

        # Auto-assign color if omitted
        if not r.get('color') or not re.match(r'^#[0-9a-fA-F]{6}$', r['color']):
            r['color'] = FALLBACK_PALETTE[idx % len(FALLBACK_PALETTE)]
            warnings.append(f"{rid}: assigned fallback color {r['color']}")

        legs = r.get('legs', [])
        if not legs or legs[-1].get('to') != 'home':
            errors.append(f"{rid}: last leg must return to 'home' (nights: 0)")

        total_nights = sum(l.get('nights', 0) for l in legs)
        exp_n = r.get('expectedNights', total_nights)
        if total_nights != exp_n:
            errors.append(f"{rid}: sum(nights)={total_nights} != expectedNights={exp_n}")

        prev = 'home'
        for li, l in enumerate(legs, 1):
            to_id = l['to']
            if to_id not in all_stops:
                errors.append(f"{rid} leg {li}: unknown stop '{to_id}' (add to portal_data/custom_stops.json)")
            pair_fwd = f"{prev}|{to_id}"
            pair_rev = f"{to_id}|{prev}"
            if pair_fwd not in all_corrs and pair_rev not in all_corrs:
                errors.append(f"{rid} leg {li}: missing highway corridor '{pair_fwd}' in portal_data/custom_corridors.json")
            h2h = calc_leg_h2h(l, is_home=(to_id == 'home'))
            if h2h >= 13.5:
                warnings.append(f"{rid} leg {li} ({prev}->{to_id}): RED day ({h2h:.1f}h H2H, {l['miles']} mi)")
            prev = to_id

        # Rocky Mountaineer schedule check if startDate provided
        if r.get('startDate'):
            d = datetime.date.fromisoformat(r['startDate'])
            for l in legs:
                if l['to'] in ('paul_lake', 'herald'):
                    if d.weekday() not in RM_EASTBOUND_DAYS:
                        warnings.append(
                            f"{rid}: Train sync leg ({l['to']}) starts on {d.strftime('%a %b %d, %Y')} "
                            f"(Rocky Mountaineer eastbound departs Mon/Tue/Fri!)"
                        )
                d += datetime.timedelta(days=l.get('nights', 0))

    return errors, warnings


def build_portal(verify=False):
    tpl_path = os.path.join(DATA_DIR, 'portal_template.html')
    tpl = open(tpl_path, 'r', encoding='utf-8').read()

    custom_stops = load_json('custom_stops.json')
    custom_corridors = load_json('custom_corridors.json')
    custom_routes = load_json('custom_routes.json')

    errors, warnings = validate_all(tpl, custom_stops, custom_corridors, custom_routes)
    for w in warnings:
        print(f"  [WARN] {w}")
    if errors:
        print("VALIDATION FAILED:")
        for e in errors:
            print(f"  [ERR]  {e}")
        sys.exit(1)

    # 1. Colors
    colors_js = ''.join(f",\n      {r['id']}: '{r['color']}'" for r in custom_routes)

    # 2. Stops
    stops_js = ''.join(
        f",\n    {sid}: {json.dumps(entry['stop'], ensure_ascii=False)}"
        for sid, entry in custom_stops.items()
    )

    # 3. Backups
    backups_js = ''.join(
        f",\n    {sid}: {json.dumps(entry['backups'], ensure_ascii=False)}"
        for sid, entry in custom_stops.items()
    )

    # 4. Corridors
    corrs_js = ''.join(
        f"    '{k}': {json.dumps(pts, separators=(',', ':'))},\n"
        for k, pts in custom_corridors.items()
    )

    # 5. Routes (strip optional build-only metadata like color/startDate if desired, or keep clean)
    routes_js_parts = []
    for r in custom_routes:
        r_obj = {k: v for k, v in r.items() if k not in ('color', 'startDate')}
        routes_js_parts.append(",\n    " + json.dumps(r_obj, indent=2, ensure_ascii=False).replace('\n', '\n    '))
    routes_js = ''.join(routes_js_parts)

    # 6. Reviews
    reviews_js = ''.join(
        f",\n    {sid}: {json.dumps(entry['review'], ensure_ascii=False)}"
        for sid, entry in custom_stops.items()
    )

    # 7. Media
    media_js = ''.join(
        f',"{sid}":{json.dumps(entry["media"], separators=(",", ":"), ensure_ascii=False)}'
        for sid, entry in custom_stops.items()
    )

    # 8. Labels
    labels_js = ''.join(
        f",\n        {sid}: {json.dumps(entry['label'], ensure_ascii=False)}"
        for sid, entry in custom_stops.items() if entry.get('label')
    )

    out = tpl
    replacements = {
        '/*__CUSTOM_ROUTE_COLORS__*/': colors_js,
        '/*__CUSTOM_STOPS__*/': stops_js,
        '/*__CUSTOM_BACKUPS__*/': backups_js,
        '/*__CUSTOM_CORRIDORS__*/': corrs_js,
        '/*__CUSTOM_ROUTES__*/': routes_js,
        '/*__CUSTOM_REVIEWS__*/': reviews_js,
        '/*__CUSTOM_MEDIA__*/': media_js,
        '/*__CUSTOM_LABELS__*/': labels_js,
    }
    for marker, val in replacements.items():
        assert marker in out, f"Missing marker {marker} in portal_template.html"
        out = out.replace(marker, val, 1)

    for fname in ('index.html', 'camping_route_portal.html'):
        out_path = os.path.join(ROOT, fname)
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(out)

    print(
        f"Built index.html & camping_route_portal.html ({len(out):,} chars) | "
        f"{len(custom_stops)} custom stops | {len(custom_corridors)} custom corridors | "
        f"{len(custom_routes)} custom routes ({', '.join(r['id'] for r in custom_routes)})"
    )

    if verify:
        run_chrome_verify(custom_routes)


def run_chrome_verify(custom_routes):
    url = f"file://{os.path.join(ROOT, 'index.html')}"
    cmd = [
        'google-chrome', '--headless=new', '--disable-gpu', '--no-sandbox',
        '--virtual-time-budget=4500', '--dump-dom', url
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    dom = res.stdout

    m = re.search(r'id="testBadgeBtn"[^>]*>([^<]+)', dom)
    badge = m.group(1).strip() if m else '<not found>'
    print(f"Chrome Diagnostics Badge: {badge}")
    if 'Fail' in badge or '✓ 11/12' not in badge:
        print("ERROR: Automated portal tests did not pass cleanly!")
        sys.exit(1)

    # Confirm every custom route pill rendered with a real hex color (not undefined!)
    for r in custom_routes:
        rid = r['id']
        if f'data-route="{rid}"' not in dom:
            print(f"ERROR: Route {rid} not rendered in DOM!")
            sys.exit(1)
        if f'background:{r["color"]}' not in dom and f'background: {r["color"]}' not in dom:
            print(f"ERROR: Route {rid} color {r['color']} not found in DOM!")
            sys.exit(1)

    if 'background:undefined' in dom or 'border-left-color:undefined' in dom:
        print("ERROR: Found 'undefined' color styling in rendered DOM!")
        sys.exit(1)

    print(f"Chrome Verification PASSED for all routes including {', '.join(r['id'] for r in custom_routes)}!")


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Build and verify the Airstream Route Comparison Portal.')
    ap.add_argument('--verify', action='store_true', help='Run headless Chrome verification after building')
    args = ap.parse_args()
    build_portal(verify=args.verify)
