"""Modelos entrenados por versión y horizonte usados por la aplicación."""
from functools import lru_cache
import json
from pathlib import Path

import joblib

MODEL_DIR = Path(__file__).resolve().parent / 'modelos'
HORIZONS = (1, 6, 12)


def _manifest():
    path = MODEL_DIR / 'activo.json'
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8'))
    return {'version': 'v3', 'horizontes': {}}


def models(version='v3'):
    return _load_models(version)


@lru_cache(maxsize=2)
def _load_models(version):
    if version not in ('v3', 'v4'):
        raise ValueError('Versión de modelo desconocida')
    selection = _manifest().get('horizontes', {}) if version == 'v4' else {}
    bundles = {}
    for horizon in HORIZONS:
        source = selection.get(str(horizon), version)
        if source == 'v3' and version == 'v4':
            bundles[horizon] = _load_models('v3')[horizon]
        else:
            bundles[horizon] = joblib.load(MODEL_DIR / source / f'modelo_{horizon}h.joblib')
    return bundles


def current_version():
    return _manifest()['version']
