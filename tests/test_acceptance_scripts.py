"""Decision rules of the TP controller scripts (acceptance/scripts), run outside PT with stub modules."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "acceptance" / "scripts"


@pytest.fixture
def load(monkeypatch):
    stubs = {"gpio": dict(A0=0, A1=1, A2=2, A3=3, HIGH=1023, LOW=0, analogRead=None, analogWrite=None,
                          digitalRead=None, customRead=None, customWrite=None),
             "time": dict(delay=None), "physical": dict(devicesAt=None, getDeviceProperty=None),
             "ioeclient": dict(IoEClient=None)}
    for name, attrs in stubs.items():
        mod = types.ModuleType(name)
        mod.__dict__.update(attrs)
        mod.__all__ = list(attrs)
        monkeypatch.setitem(sys.modules, name, mod)

    def _load(name):
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    return _load


def test_street_light_rule(load):
    t = load("traffic")
    assert t.decide(t.LAMP_OFF, "Old-Car", True) == t.LAMP_ON      # car + dark -> on
    assert t.decide(t.LAMP_OFF, "Old-Car", False) == t.LAMP_OFF    # car in daylight -> off
    assert t.decide(t.LAMP_OFF, "", True) == t.LAMP_OFF            # dark, no car -> off
    # once on, the photo sensor sees the lamp itself: stay on while the car is in view, off when it leaves
    assert t.decide(t.LAMP_ON, "Old-Car", False) == t.LAMP_ON
    assert t.decide(t.LAMP_ON, "", False) == t.LAMP_OFF


def test_grid_source_rule(load):
    g = load("grid")
    assert g.choose(0, 0) == (0, 0)          # nothing produced: battery input off
    assert g.choose(55.0, 30.0) == (1, 55)   # solar produces more -> solar
    assert g.choose(20.0, 120.4) == (2, 120) # wind produces more -> wind
    assert g.choose(40.0, 40.0) == (1, 40)   # tie -> solar (no moving parts)


def test_parking_rule(load):
    p = load("parking")
    assert p.occupied(321) and not p.occupied(0) and not p.occupied(p.THRESHOLD)
