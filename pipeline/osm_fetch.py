"""Fetch residential areas and building footprints for a city bbox from Overpass or a local .osm.pbf extract.

usage: python osm_fetch.py <city> [path/to/extract.osm.pbf]  -> out/<city>/osm_areas.geojson, osm_buildings.geojson, osm_pois.json
"""
import json
import pathlib
import socket
import sys
import time
import urllib.parse
import urllib.request

# Prefer IPv4 so macOS IPv6 routes don't stall TLS handshakes
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
    except socket.gaierror:
        return _orig_getaddrinfo(host, port, family, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "osm"
OUT = ROOT / "out"
CITIES = json.loads((ROOT.parent / "data" / "cities.json").read_text())
CITY = next((a for a in sys.argv[1:] if a in CITIES), "ahmedabad-gandhinagar")
BBOX = tuple(CITIES[CITY]["bbox"])  # south, west, north, east
OUT = OUT / CITY
CACHE = CACHE / CITY
MIRRORS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


def overpass(query, name):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{name}.json"
    if f.exists():
        return json.loads(f.read_text())
    body = urllib.parse.urlencode({"data": query}).encode()
    for url in MIRRORS * 2:
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "flat-finder/0.1"})
            raw = urllib.request.urlopen(req, timeout=300).read()
            data = json.loads(raw)
            f.write_bytes(raw)
            return data
        except Exception as e:
            print("mirror failed", url, e, flush=True)
            time.sleep(10)
    raise SystemExit("all Overpass mirrors failed")


def _pts(geom):
    return [(round(p["lon"], 6), round(p["lat"], 6)) for p in geom]


def ring_from_relation(el):
    """Join a multipolygon relation's outer member ways into closed rings."""
    segs = [_pts(m["geometry"]) for m in el.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
    rings = []
    while segs:
        ring = segs.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, s in enumerate(segs):
                if s[0] == ring[-1]:
                    ring += s[1:]
                elif s[-1] == ring[-1]:
                    ring += s[::-1][1:]
                elif s[-1] == ring[0]:
                    ring = s[:-1] + ring
                elif s[0] == ring[0]:
                    ring = s[::-1][:-1] + ring
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        if len(ring) >= 4:
            rings.append(ring)
    return rings


def height_of(tags):
    try:
        if tags.get("height"):
            return float(str(tags["height"]).split()[0])
        if tags.get("building:levels"):
            return float(tags["building:levels"]) * 3.2
    except ValueError:
        pass
    return None


def main():
    s, w, n, e = BBOX
    bb = f"({s},{w},{n},{e})"
    areas = overpass(f'[out:json][timeout:280];(way["landuse"="residential"]["name"]{bb};relation["landuse"="residential"]["name"]{bb};);out geom;', "areas")
    feats = []
    for el in areas["elements"]:
        rings = ring_from_relation(el) if el["type"] == "relation" else [_pts(el["geometry"])]
        for r in rings:
            feats.append({"type": "Feature", "properties": {"osm": f"{el['type']}/{el['id']}", "name": el["tags"]["name"]},
                          "geometry": {"type": "Polygon", "coordinates": [r]}})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "osm_areas.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    print("areas", len(feats))

    blds = overpass(f'[out:json][timeout:280];way["building"]{bb};out geom;', "buildings")
    bf = []
    for el in blds["elements"]:
        if "geometry" not in el:
            continue
        r = _pts(el["geometry"])
        if r[0] != r[-1]:
            r.append(r[0])
        bf.append({"type": "Feature", "properties": {"osm": el["id"], "h": height_of(el.get("tags", {}))},
                   "geometry": {"type": "Polygon", "coordinates": [r]}})
    (OUT / "osm_buildings.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": bf}))
    print("buildings", len(bf))


POI_QUERY = """[out:json][timeout:280];(
  way["leisure"="park"]{bb};relation["leisure"="park"]{bb};node["leisure"="park"]{bb};
  node["railway"="station"]{bb};node["station"="subway"]{bb};node["railway"="halt"]{bb};
  node["amenity"="school"]{bb};way["amenity"="school"]{bb};
  node["amenity"="hospital"]{bb};way["amenity"="hospital"]{bb};
  node["shop"="mall"]{bb};way["shop"="mall"]{bb};way["shop"="supermarket"]{bb};node["shop"="supermarket"]{bb};
);out center tags;"""


def poi_kind(t):
    if t.get("leisure") == "park":
        return "park"
    if t.get("station") == "subway" or "metro" in (t.get("name") or "").lower() or t.get("subway") == "yes":
        return "metro"
    if t.get("railway") in ("station", "halt"):
        return "rail"
    if t.get("amenity") in ("school", "hospital"):
        return t["amenity"]
    if t.get("shop") in ("mall", "supermarket"):
        return "shopping"
    return None


def fetch_pois():
    s, w, n, e = BBOX
    data = overpass(POI_QUERY.replace("{bb}", f"({s},{w},{n},{e})"), "pois")
    out = []
    for el in data["elements"]:
        c = el.get("center") or ({"lat": el["lat"], "lon": el["lon"]} if "lat" in el else None)
        k = poi_kind(el.get("tags", {}))
        if c and k:
            out.append({"k": k, "name": el.get("tags", {}).get("name"), "lng": round(c["lon"], 5), "lat": round(c["lat"], 5)})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "osm_pois.json").write_text(json.dumps(out))
    from collections import Counter
    print("pois", Counter(p["k"] for p in out))


def extract_from_pbf(pbf_path):
    """Extract osm_areas.geojson, osm_buildings.geojson, and osm_pois.json from a local Geofabrik PBF via osmium."""
    import osmium
    s, w, n, e = BBOX
    areas, blds, pois = [], [], []

    def in_box(lon, lat):
        return w <= lon <= e and s <= lat <= n

    class Handler(osmium.SimpleHandler):
        def node(self, nd):
            if not nd.location.valid():
                return
            lon, lat = nd.location.lon, nd.location.lat
            if not in_box(lon, lat):
                return
            t = dict(nd.tags)
            k = poi_kind(t)
            if k:
                pois.append({"k": k, "name": t.get("name"), "lng": round(lon, 5), "lat": round(lat, 5)})

        def area(self, a):
            t = dict(a.tags)
            want_res = t.get("landuse") == "residential" and "name" in t
            want_bld = "building" in t
            k = poi_kind(t)
            if not (want_res or want_bld or k):
                return
            try:
                outer = next(iter(a.outer_rings()), None)
                if not outer:
                    return
                pts = [(round(nd.lon, 6), round(nd.lat, 6)) for nd in outer]
                if len(pts) < 4:
                    return
                cx = sum(p[0] for p in pts) / len(pts)
                cy = sum(p[1] for p in pts) / len(pts)
                if not in_box(cx, cy):
                    return
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
                if want_res:
                    kind = "way" if a.from_way() else "relation"
                    areas.append({"type": "Feature", "properties": {"osm": f"{kind}/{a.orig_id()}", "name": t["name"]},
                                  "geometry": {"type": "Polygon", "coordinates": [pts]}})
                if want_bld:
                    blds.append({"type": "Feature", "properties": {"osm": a.orig_id(), "h": height_of(t)},
                                 "geometry": {"type": "Polygon", "coordinates": [pts]}})
                if k:
                    pois.append({"k": k, "name": t.get("name"), "lng": round(cx, 5), "lat": round(cy, 5)})
            except Exception:
                pass

    Handler().apply_file(str(pbf_path), locations=True, idx="flex_mem")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "osm_areas.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": areas}))
    (OUT / "osm_buildings.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": blds}))
    (OUT / "osm_pois.json").write_text(json.dumps(pois))
    from collections import Counter
    print("areas", len(areas), "buildings", len(blds), "pois", Counter(p["k"] for p in pois))


if __name__ == "__main__":
    pbf = next((pathlib.Path(a) for a in sys.argv[1:] if a.endswith(".osm.pbf")), None)
    if pbf is None:
        default_pbf = ROOT / "cache" / "osm" / "western-zone-latest.osm.pbf"
        if default_pbf.exists() and "overpass" not in sys.argv:
            pbf = default_pbf
    if pbf is not None:
        extract_from_pbf(pbf)
    elif "pois" in sys.argv:
        fetch_pois()
    else:
        main()
        fetch_pois()
