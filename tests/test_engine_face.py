import inspect

import bq
import sf


def test_both_engines_show_the_same_read_face():
    for name in ("connect", "scalar", "frame"):
        assert callable(getattr(sf, name)) and callable(getattr(bq, name))
    assert list(inspect.signature(sf.frame).parameters) == list(inspect.signature(bq.frame).parameters) == ["conn", "sql"]
