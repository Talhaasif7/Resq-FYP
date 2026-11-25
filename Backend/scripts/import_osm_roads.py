"""Import a bounded Overpass JSON road extract; no external calls or fixture roads.

The graph is replaced atomically per named region. OSM node IDs preserve real
intersections and grade separation; roads are never joined by coordinate proximity.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from uuid import NAMESPACE_URL, uuid5

from dotenv import dotenv_values
import psycopg

from migrate_supabase import BACKEND, connection_parameters

DRIVING = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
           "living_street", "service", "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}


def road_directions(tags: dict[str, str]) -> tuple[bool, bool] | None:
    if tags.get("highway") not in DRIVING or tags.get("area") == "yes":
        return None
    if any(tags.get(key) in {"no", "private", "destination", "delivery", "customers"}
           for key in ("access", "vehicle", "motor_vehicle", "motorcar")):
        return None
    direction = tags.get("oneway", "yes" if tags.get("junction") == "roundabout" or tags.get("highway") == "motorway" else "no")
    if direction == "-1":
        return False, True
    return True, direction not in {"yes", "1", "true"}


def load_extract(path: Path) -> tuple[dict[int, tuple[float, float]], list[tuple[int, int, int, int, bool, bool]]]:
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Use regional extracts of at most 128 MB.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("remark"):
        raise ValueError("The Overpass extract is incomplete.")
    nodes = {element["id"]: (float(element["lon"]), float(element["lat"]))
             for element in data["elements"] if element["type"] == "node"}
    edges = []
    for element in data["elements"]:
        if element["type"] != "way":
            continue
        directions = road_directions(element.get("tags", {}))
        if not directions:
            continue
        ids = element["nodes"]
        for segment, (source, target) in enumerate(zip(ids, ids[1:])):
            if source not in nodes or target not in nodes:
                raise ValueError("The extract has missing road nodes; re-download it.")
            if source == target or nodes[source] == nodes[target]:
                continue
            edges.append((element["id"], segment, source, target, *directions))
    used = {node for edge in edges for node in (edge[2], edge[3])}
    return {node: nodes[node] for node in used}, edges


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    parser.add_argument("--pooler-host")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true", help="Validate the local file only; never connect to a database")
    parser.add_argument("--replace", action="store_true", help="Explicitly allow replacing an existing named road region")
    args = parser.parse_args()
    west, south, east, north = args.bbox
    if not (60 <= west < east <= 78 and 23 <= south < north <= 37.5 and east-west <= 1.5 and north-south <= 1.5):
        parser.error("Use a bounded Pakistan coverage area no larger than 1.5 degrees on either axis.")
    nodes, edges = load_extract(args.file)
    if not nodes or not edges:
        raise ValueError("No navigable roads in this extract.")
    if any(not (-180 <= lon <= 180 and -90 <= lat <= 90) for lon, lat in nodes.values()):
        raise ValueError("Invalid road coordinates.")
    region_id = uuid5(NAMESPACE_URL, "resq:osm:" + args.name)
    print(json.dumps({"region": args.name, "nodes": len(nodes), "segments": len(edges),
                      "node_degrees": dict(Counter(Counter(node for edge in edges for node in (edge[2],edge[3])).values())),
                      "apply": args.apply}), flush=True)
    if args.dry_run or not args.apply:
        return 0
    import os
    values = {**dotenv_values(BACKEND / ".env"), **os.environ}
    parameters = connection_parameters(values.get("DATABASE_URL", ""), values.get("SUPABASE_URL", ""),
                                        args.pooler_host, str(BACKEND / "config" / "supabase-root-ca.crt"))
    with psycopg.connect(**parameters) as connection:
        with connection.transaction():
            connection.execute("SET LOCAL search_path=public,extensions")
            connection.execute("SET LOCAL lock_timeout='5s'")
            connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(region_id),))
            if connection.execute("SELECT 1 FROM public.routing_regions WHERE id=%s", (region_id,)).fetchone() and not args.replace:
                raise ValueError("This road region already exists. Review it before using --replace.")
            connection.execute("INSERT INTO public.routing_regions(id,name,coverage) VALUES(%s,%s,ST_MakeEnvelope(%s,%s,%s,%s,4326)) "
                               "ON CONFLICT(id) DO UPDATE SET name=excluded.name,coverage=excluded.coverage,imported_at=now(),active=true",
                               (region_id, args.name, west, south, east, north))
            connection.execute("DELETE FROM public.routing_edges WHERE region_id=%s", (region_id,))
            connection.execute("DELETE FROM public.routing_nodes WHERE region_id=%s", (region_id,))
            with connection.cursor().copy("COPY public.routing_nodes(region_id,id,geom) FROM STDIN") as copy:
                for node, (lon, lat) in nodes.items():
                    copy.write_row((region_id, node, f"SRID=4326;POINT({lon} {lat})"))
            with connection.cursor().copy("COPY public.routing_edges(region_id,osm_way_id,segment,source,target,geom,forward_allowed,reverse_allowed) FROM STDIN") as copy:
                for way, segment, source, target, forward, reverse in edges:
                    a, b = nodes[source], nodes[target]
                    copy.write_row((region_id, way, segment, source, target,
                        f"SRID=4326;LINESTRING({a[0]} {a[1]},{b[0]} {b[1]})", forward, reverse))
            connection.execute("ANALYZE public.routing_edges")
            connection.execute("ANALYZE public.routing_nodes")
        print(json.dumps({"imported": True, "region": args.name, "region_id": str(region_id), "source": "OpenStreetMap"}), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"import_failed": type(exc).__name__, "committed": False}), file=sys.stderr)
        raise SystemExit(1) from None
