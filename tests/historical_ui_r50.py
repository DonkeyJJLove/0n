"""Exact historical UI inputs for recorded mission regression fixtures.

Never substitute the current product UI for a source pin from an old attempt.
Assertions, recorded prefixes and source pins remain unchanged.
"""
from pathlib import Path
from hashlib import sha256

PINS = {
    'src/lion_studio/web/scene-controls.js': '13802f0af9598478d69a453439bcc0ea70e89e36ad6644e91786f34ee806e9a9',
    'src/lion_studio/web/scene-controls.css': '94ea53af73eeb165befb17bef390fb3d553a29c84e93618c718b1653333aded2',
}

def source_bytes(name):
    if name in PINS:
        path = Path(__file__).parent / 'fixtures/r50_historical_ui' / Path(name).name
        raw = path.read_bytes()
        assert sha256(raw).hexdigest() == PINS[name], 'Historical fixture changed: ' + name
        return raw
    assert name == 'src/lion_studio/web/renderer.js', 'Unexpected historical input'
    return (Path(__file__).resolve().parents[1] / name).read_bytes()
