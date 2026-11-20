import pytest

from ptbridge.catalog import LINK_TYPES, Catalog, clear_catalog, get_catalog

PT_VALUE = {
    "devices": [{"model": "2911", "type": 0}, {"model": "2911", "type": 0},
                {"model": "2960-24TT", "type": 1}, {"model": "PC-PT", "type": 8},
                {"model": "MCU-PT", "type": 36}],
    "modules": [{"model": "HWIC-2T", "type": 2}, {"model": "HWIC-2T", "type": 2}],
}


def test_from_pt_dedupes():
    c = Catalog.from_pt(PT_VALUE)
    assert c.models == {"2911": 0, "2960-24TT": 1, "PC-PT": 8, "MCU-PT": 36}
    assert c.modules == {"HWIC-2T": 2}


def test_type_of_known_model():
    assert Catalog.from_pt(PT_VALUE).type_of("MCU-PT") == 36


def test_unknown_model_suggests():
    with pytest.raises(KeyError) as e:
        Catalog.from_pt(PT_VALUE).type_of("2960")
    assert "2960-24TT" in str(e.value)


def test_link_types_values():
    assert LINK_TYPES["straight"] == 8100 and LINK_TYPES["custom_io"] == 8114
    assert LINK_TYPES["serial"] == 8106 and len(LINK_TYPES) == 15


def test_get_catalog_is_cached():
    calls = []

    def run(code, timeout=30.0):
        calls.append(code)
        return {"ok": True, "value": PT_VALUE}

    clear_catalog()
    assert get_catalog(run).type_of("2911") == 0
    get_catalog(run)
    assert calls == ["return ptb.catalog();"]
    clear_catalog()


def test_get_catalog_raises_on_pt_error():
    clear_catalog()
    with pytest.raises(RuntimeError, match="boom"):
        get_catalog(lambda code, timeout=30.0: {"ok": False, "error": "boom"})
