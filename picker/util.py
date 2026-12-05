"""Small shared helpers: .env loading, JSON files written atomically, the imported legacy scripts."""
import glob
import importlib.util
import json
import os
import re
import sys
import tempfile
import threading

from . import config

_lock = threading.RLock()


def load_env_files():
    """KEY=value lines from config.ENV_FILES; values already in the environment win."""
    for path in config.ENV_FILES:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
                if not m or line.lstrip().startswith("#"):
                    continue
                value = m.group(2)
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                os.environ.setdefault(m.group(1), value)


def newest(patterns):
    files = [f for p in patterns for f in glob.glob(p)]
    return max(files, key=os.path.getmtime) if files else None


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    """Write to a temp file and rename, so a crash never leaves half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _lock:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)


def _import_file(name, path):
    if not os.path.exists(path):
        raise RuntimeError(f"{path} not found. Set SHOPIFY_IMAGES_DIR in picker/config.py.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_legacy = {}


def legacy(name):
    """The existing shopify-images scripts, imported as modules (their main() is never run)."""
    if name not in _legacy:
        _legacy[name] = _import_file(f"_popstock_{name}", os.path.join(config.SHOPIFY_IMAGES_DIR, f"{name}.py"))
    return _legacy[name]


def orderin():
    return legacy("orderin_lister")


def coverfinder():
    return legacy("cover_finder")


def norm_key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def norm_text(s):
    """Artist/title comparison key: cover_finder.norm (drops brackets, 'the', 'ep', punctuation)."""
    return coverfinder().norm(s)


def money(x):
    return f"{x:.2f}"
