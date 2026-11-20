"""Device/module catalog read from Packet Tracer itself, plus link type ids."""
import difflib
from dataclasses import dataclass, field
from typing import Callable

Run = Callable[[str, float], dict]

# Verified in PT 9.0.1 (Cable/Antenna getConnectionType values and Builder's table).
LINK_TYPES: dict[str, int] = {
    "straight": 8100, "cross": 8101, "roll": 8102, "fiber": 8103, "phone": 8104,
    "cable": 8105, "serial": 8106, "auto": 8107, "console": 8108, "wireless": 8109,
    "coaxial": 8110, "octal": 8111, "cellular": 8112, "usb": 8113, "custom_io": 8114,
}


@dataclass
class Catalog:
    models: dict[str, int] = field(default_factory=dict)
    modules: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_pt(cls, value: dict) -> "Catalog":
        return cls(
            models={d["model"]: d["type"] for d in value.get("devices", [])},
            modules={m["model"]: m["type"] for m in value.get("modules", [])},
        )

    def type_of(self, model: str) -> int:
        if model in self.models:
            return self.models[model]
        close = difflib.get_close_matches(model, self.models, n=5, cutoff=0.4)
        hint = f" Did you mean: {', '.join(close)}?" if close else ""
        raise KeyError(f"Unknown device model '{model}'.{hint}")

    def module_type_of(self, model: str) -> int:
        if model in self.modules:
            return self.modules[model]
        close = difflib.get_close_matches(model, self.modules, n=5, cutoff=0.4)
        hint = f" Did you mean: {', '.join(close)}?" if close else ""
        raise KeyError(f"Unknown module '{model}'.{hint}")


_cached: Catalog | None = None


def get_catalog(run: Run) -> Catalog:
    global _cached
    if _cached is None:
        result = run("return ptb.catalog();", 30)
        if not result.get("ok"):
            raise RuntimeError(f"could not read PT's device catalog: {result.get('error')}")
        _cached = Catalog.from_pt(result["value"])
    return _cached


def clear_catalog() -> None:
    global _cached
    _cached = None
