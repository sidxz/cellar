"""Every on-disk write hangs off STORAGE_ROOT (the mounted volume in prod)."""

from pathlib import Path

import pytest

from cellar.infrastructure.temporal.activities.file_parsing import save_upload_to_storage


def test_bulk_import_upload_is_saved_under_storage_root(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    saved = Path(save_upload_to_storage(b"a,b\n1,2\n", "upload.csv"))
    assert saved.read_bytes() == b"a,b\n1,2\n"
    assert saved.parent.parent == tmp_path / "bulk-imports"


@pytest.mark.parametrize("folder", ["../", "{root}/", "plates/../../"])
def test_folders_in_an_uploaded_file_name_are_dropped(monkeypatch, tmp_path, folder):
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    name = folder.format(root=tmp_path) + "upload.csv"
    saved = Path(save_upload_to_storage(b"a,b\n1,2\n", name)).resolve()
    assert saved.read_bytes() == b"a,b\n1,2\n"
    assert saved.name == "upload.csv"
    assert saved.parent.parent == (tmp_path / "bulk-imports").resolve()
