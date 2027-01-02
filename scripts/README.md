# Modular Route Management — Airstream Route Portal

Instead of editing the 680 KB `index.html` by hand, all custom stops, highway corridors, and routes live in clean JSON files under `portal_data/` and are compiled + verified automatically by `scripts/build_portal.py`.

## Directory Layout
- `portal_data/custom_routes.json` — Custom routes (`S1`, `S2`, `S3`, …) with `id`, `color`, `startDate`, `expectedNights`, `highlights`, and `legs`.
- `portal_data/custom_stops.json` — Custom stops (e.g. `jasper`, `philipsburg_mt`), bundling stop metadata, 2+ backup campgrounds, camper review, media photo/links, and map label in one place.
- `portal_data/custom_corridors.json` — Multi-point highway polylines (`"from_id|to_id": [[lat, lng], ...]`) for any custom leg not already in the base template.
- `portal_data/portal_template.html` — Base portal HTML with clean injection markers.

## Common Workflows

### 1. View schedule, Rocky Mountaineer alignment & H2H alerts for all custom routes
```bash
python3 scripts/add_route.py --summary
```

### 2. Add a new route (`S3`) in 3 steps
```bash
# Step 1: Scaffold a starter JSON file
python3 scripts/add_route.py --scaffold S3 --start 2027-07-02 --out /tmp/s3.json

# Step 2: Edit /tmp/s3.json with your stops, nights, miles & carHrs

# Step 3: Register, rebuild index.html + camping_route_portal.html, and verify in headless Chrome
python3 scripts/add_route.py --from-json /tmp/s3.json --build --verify
```

### 3. Rebuild & verify after editing any JSON file directly
```bash
python3 scripts/build_portal.py --verify
```
`--verify` checks:
- Every stop ID, backup GPS distance (`0.1–90 mi`), highway corridor (`>=3 pts`), route hex color, night sum, and Rocky Mountaineer Mon/Tue/Fri sync.
- Headless Chrome renders `index.html` with **`✓ 11/12 Tests`**, zero `undefined` colors, and every custom route present in the DOM.
