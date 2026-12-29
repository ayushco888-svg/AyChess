"""Tests for path-only local .gguf model selection and state."""

import pytest

from app.services import llm_explainer


def _isolate(monkeypatch, tmp_path):
    monkeypatch.delenv("AYCHESS_MODEL_PATH", raising=False)
    settings_file = tmp_path / "settings.json"
    pointer_file = tmp_path / "Model" / "selected_model_path.txt"
    monkeypatch.setattr(llm_explainer, "_settings_file", lambda: settings_file)
    monkeypatch.setattr(llm_explainer, "_model_pointer_file", lambda: pointer_file)
    return settings_file, pointer_file


def test_none_state_when_nothing_selected(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    state = llm_explainer.resolve_local_model_state()
    assert state == {"state": "none", "path": "", "name": ""}
    assert llm_explainer.find_model_path() is None


def test_does_not_scan_model_folder(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    model_dir = tmp_path / "Model"
    model_dir.mkdir()
    (model_dir / "random.gguf").write_bytes(b"x")
    assert llm_explainer.resolve_local_model_state()["state"] == "none"
    assert llm_explainer.find_model_path() is None


def test_save_and_resolve_gguf_path(monkeypatch, tmp_path):
    settings_file, pointer_file = _isolate(monkeypatch, tmp_path)
    external = tmp_path / "elsewhere" / "my-model-Q4_K_M.gguf"
    external.parent.mkdir()
    external.write_bytes(b"x")

    saved = llm_explainer.save_model_path(str(external))
    assert saved == external.resolve()
    assert settings_file.is_file()
    assert pointer_file.read_text(encoding="utf-8").strip() == str(external.resolve())

    state = llm_explainer.resolve_local_model_state()
    assert state == {
        "state": "ready",
        "path": str(external.resolve()),
        "name": "my-model-Q4_K_M.gguf",
    }
    assert llm_explainer.find_model_path() == external.resolve()


def test_rejects_non_gguf_extension(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    bad = tmp_path / "model.bin"
    bad.write_bytes(b"x")
    with pytest.raises(ValueError, match=r"\.gguf"):
        llm_explainer.save_model_path(str(bad))


def test_missing_state_when_saved_file_deleted(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    external = tmp_path / "gone.gguf"
    external.write_bytes(b"x")
    llm_explainer.save_model_path(str(external))
    external.unlink()

    state = llm_explainer.resolve_local_model_state()
    assert state["state"] == "missing"
    assert state["name"] == "gone.gguf"
    assert state["path"] == str(external.resolve())
    assert llm_explainer.find_model_path() is None


def test_clear_removes_saved_path(monkeypatch, tmp_path):
    settings_file, pointer_file = _isolate(monkeypatch, tmp_path)
    external = tmp_path / "keep.gguf"
    external.write_bytes(b"x")
    llm_explainer.save_model_path(str(external))
    llm_explainer.clear_saved_model_path()

    assert not pointer_file.exists()
    assert llm_explainer.resolve_local_model_state() == {"state": "none", "path": "", "name": ""}
