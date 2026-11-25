import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).parents[1]/"scripts"))
from import_osm_roads import load_extract, road_directions


@pytest.mark.parametrize("tags,expected",[
    ({"highway":"residential","oneway":"-1"},(False,True)),
    ({"highway":"residential","junction":"roundabout"},(True,False)),
    ({"highway":"motorway","oneway":"no"},(True,True)),
    ({"highway":"service","access":"private"},None),
    ({"highway":"residential","motor_vehicle":"no"},None),
    ({"highway":"footway"},None),
])
def test_osm_direction_and_vehicle_access_restrictions(tags,expected):
    assert road_directions(tags)==expected


def test_coincident_coordinates_do_not_connect_grade_separated_roads(tmp_path):
    elements=[{"type":"node","id":idx,"lon":lon,"lat":31.5} for idx,lon in [(1,74.30),(2,74.31),(3,74.31),(4,74.32)]]
    elements.extend([{"type":"way","id":11,"nodes":[1,2],"tags":{"highway":"primary"}},
                     {"type":"way","id":12,"nodes":[3,4],"tags":{"highway":"primary"}}])
    path=tmp_path/"roads.json";path.write_text(json.dumps({"elements":elements}))
    nodes,edges=load_extract(path)
    assert nodes[2]==nodes[3]
    assert edges[0][3]!=edges[1][2]


def test_incomplete_osm_graph_is_rejected(tmp_path):
    path=tmp_path/"roads.json";path.write_text(json.dumps({"elements":[{"type":"way","id":11,"nodes":[1,2],"tags":{"highway":"primary"}}]}))
    with pytest.raises(ValueError,match="missing road nodes"):
        load_extract(path)
