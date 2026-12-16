"""Display strings only. Never translate stored identifiers or personal records."""
from functools import lru_cache
from pathlib import Path
import json
import paths
import settings


def english():
    return settings.get("language","zh-CN") == "en"


@lru_cache(maxsize=1)
def catalog():
    return json.loads((Path(paths.resource_dir())/"web"/"en.json").read_text("utf8"))


def label(value):
    return catalog().get(value,value) if english() else value
