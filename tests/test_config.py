from ptbridge.config import load_or_create_token, port


def test_token_is_created_then_reused(tmp_path):
    p = tmp_path / "token"
    t1 = load_or_create_token(p)
    assert len(t1) >= 32 and p.read_text().strip() == t1
    assert load_or_create_token(p) == t1


def test_port_env_override(monkeypatch):
    monkeypatch.setenv("PTB_PORT", "55000")
    assert port() == 55000


def test_data_dir_is_outside_appdata(monkeypatch, tmp_path):
    # MSIX apps (Claude desktop) silently redirect AppData writes, so the token
    # must live in the home folder where every process sees the same file.
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    from ptbridge.config import data_dir
    assert data_dir() == tmp_path / ".pt-claude-bridge"


def test_port_default(monkeypatch):
    monkeypatch.delenv("PTB_PORT", raising=False)
    assert port() == 54321
