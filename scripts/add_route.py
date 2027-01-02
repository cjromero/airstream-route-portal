#!/usr/bin/env python3
"""
Standardized helper to inspect, scaffold, or register a new custom route into
portal_data/custom_routes.json and rebuild + verify the portal automatically.

Examples:
  # Print schedule, Rocky Mountaineer alignment, miles & H2H alerts for all custom routes:
  python3 scripts/add_route.py --summary

  # Scaffold a starter JSON template for a new route S3:
  python3 scripts/add_route.py --scaffold S3 --start 2027-07-02 --out /tmp/s3.json

  # Register (add or update) a route from a JSON file and rebuild + verify in Chrome:
  python3 scripts/add_route.py --from-json /tmp/s3.json --build --verify
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import build_portal as bp

ROUTES_FILE = os.path.join(bp.DATA_DIR, 'custom_routes.json')


def print_route_summary(r):
    legs = r['legs']
    tot_n = sum(l['nights'] for l in legs)
    tot_mi = sum(l['miles'] for l in legs)
    tot_car = sum(l['carHrs'] for l in legs)
    start_str = r.get('startDate', '2027-07-02')
    d = datetime.date.fromisoformat(start_str)
    print(f"\n=== {r['id']} ({r.get('color','auto')}) — {tot_n} nights · {tot_mi:,} mi · {tot_car:.1f}h car ===")
    print(f"    {r['name']}")
    prev = 'home'
    for idx, l in enumerate(legs, 1):
        out = d + datetime.timedelta(days=l['nights'])
        h2h = bp.calc_leg_h2h(l, is_home=(l['to'] == 'home'))
        flag = ' [RED]' if h2h >= 13.5 else (' [YEL]' if h2h >= 11.0 else '')
        rm = ''
        if l['to'] in ('paul_lake', 'herald'):
            ok = d.weekday() in bp.RM_EASTBOUND_DAYS
            rm = f" <-- RM Train Sync ({'OK ' + d.strftime('%a') if ok else 'MISMATCH ' + d.strftime('%a')})"
        date_col = f"{d.strftime('%a %b %d')} -> {out.strftime('%a %b %d')}" if l['nights'] > 0 else f"Home {d.strftime('%a %b %d')}"
        print(f"  {idx:2d}. {prev:14s} -> {l['to']:14s} | {l['nights']}n | {date_col:24s} | {l['miles']:3d} mi | {h2h:4.1f}h H2H{flag}{rm}")
        d = out
        prev = l['to']


def scaffold_route(route_id, start_date, out_path):
    template = {
        "id": route_id,
        "color": "#9333ea",
        "startDate": start_date,
        "name": f"{route_id} Custom: Describe your route highlights here",
        "shortName": f"{route_id} Custom (30n)",
        "customBudget": True,
        "expectedNights": 30,
        "syncType": "Paul Lake PP / Kamloops (RM Train Sync)",
        "highlights": "Edit stops, nights, and road notes, then run: python3 scripts/add_route.py --from-json <file> --build --verify",
        "legs": [
            { "to": "bear_lake", "nights": 1, "miles": 448, "carHrs": 7.0, "diff": 2.0, "needsDump": False, "delayHrs": 0.25, "roadNote": "I-25 N -> I-80 W -> UT-30" },
            { "to": "philipsburg_mt", "nights": 1, "miles": 378, "carHrs": 6.1, "diff": 2.1, "needsDump": False, "delayHrs": 0.2, "roadNote": "I-15 N -> MT-1" },
            { "to": "coeur_dalene", "nights": 2, "miles": 245, "carHrs": 4.1, "diff": 2.1, "needsDump": False, "delayHrs": 0.2, "roadNote": "I-90 W" },
            { "to": "leavenworth", "nights": 2, "miles": 226, "carHrs": 4.5, "diff": 2.3, "needsDump": False, "delayHrs": 0.2, "roadNote": "US-2 W" },
            { "to": "van_fc", "nights": 8, "miles": 192, "carHrs": 4.3, "diff": 2.8, "needsDump": False, "delayHrs": 0.75, "roadNote": "Stevens Pass -> Peace Arch" },
            { "to": "paul_lake", "nights": 1, "miles": 215, "carHrs": 3.6, "diff": 2.7, "needsDump": False, "delayHrs": 0.25, "roadNote": "Coquihalla Hwy 5 -> Kamloops (RM Day 1)" },
            { "to": "banff_pm", "nights": 8, "miles": 276, "carHrs": 4.8, "diff": 3.2, "needsDump": False, "delayHrs": 0.3, "roadNote": "Rogers Pass -> Banff (RM Day 2)" },
            { "to": "glacier_sm", "nights": 2, "miles": 262, "carHrs": 4.6, "diff": 2.2, "needsDump": True, "delayHrs": 0.5, "roadNote": "AB-2 S -> Piegan Border" },
            { "to": "yell_mad", "nights": 4, "miles": 348, "carHrs": 5.9, "diff": 2.1, "needsDump": True, "delayHrs": 0.25, "roadNote": "US-89 -> I-15 -> US-191" },
            { "to": "teton", "nights": 1, "miles": 78, "carHrs": 2.0, "diff": 1.8, "needsDump": False, "delayHrs": 0.2, "roadNote": "Yellowstone South Entrance" },
            { "to": "home", "nights": 0, "miles": 548, "carHrs": 8.9, "diff": 2.3, "needsDump": True, "delayHrs": 0.35, "roadNote": "US-287 S -> I-80 E -> I-25 S Home" }
        ]
    }
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(template, f, indent=2, ensure_ascii=False)
    print(f"Scaffolded starter route {route_id} -> {out_path}")


def register_route(json_path):
    with open(json_path, 'r', encoding='utf-8') as f:
        new_r = json.load(f)
    routes = bp.load_json('custom_routes.json')
    replaced = False
    for i, r in enumerate(routes):
        if r['id'] == new_r['id']:
            routes[i] = new_r
            replaced = True
            break
    if not replaced:
        routes.append(new_r)
    with open(ROUTES_FILE, 'w', encoding='utf-8') as f:
        json.dump(routes, f, indent=2, ensure_ascii=False)
    print(f"{'Updated' if replaced else 'Added'} route {new_r['id']} in portal_data/custom_routes.json")
    print_route_summary(new_r)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Manage custom routes for the Airstream Route Portal.')
    ap.add_argument('--summary', action='store_true', help='Print schedule & H2H summary for all custom routes')
    ap.add_argument('--scaffold', metavar='ROUTE_ID', help='Generate a starter JSON file for a new route ID (e.g. S3)')
    ap.add_argument('--start', default='2027-07-02', help='Start date YYYY-MM-DD for scaffold')
    ap.add_argument('--out', default='/tmp/new_route.json', help='Output path for --scaffold')
    ap.add_argument('--from-json', metavar='FILE', help='Add or update a route from a JSON file')
    ap.add_argument('--build', action='store_true', help='Rebuild index.html & camping_route_portal.html')
    ap.add_argument('--verify', action='store_true', help='Run headless Chrome verification after build')
    args = ap.parse_args()

    if args.scaffold:
        scaffold_route(args.scaffold, args.start, args.out)
    if args.from_json:
        register_route(args.from_json)
    if args.summary or (not args.scaffold and not args.from_json and not args.build):
        for r in bp.load_json('custom_routes.json'):
            print_route_summary(r)
    if args.build or args.verify:
        bp.build_portal(verify=args.verify)
