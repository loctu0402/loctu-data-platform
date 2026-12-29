import json

import pytest
from kb import MANIFEST

needs_manifest = pytest.mark.skipif(not MANIFEST.exists(), reason="run make parse first")


@needs_manifest
def test_the_descriptions_of_gold_and_of_no_other_layer_reach_the_warehouse():
    nodes = json.loads(MANIFEST.read_text(encoding="utf-8"))["nodes"].values()
    models = [node for node in nodes if node["resource_type"] == "model" and node["package_name"] == "data_platform"]
    persisted = {node["name"] for node in models if node["config"]["persist_docs"] == {"relation": True, "columns": True}}
    assert persisted == {node["name"] for node in models if node["config"]["schema"] == "gold"}
    assert all(node["description"] and all(column["description"] for column in node["columns"].values())
               for node in models if node["name"] in persisted)
