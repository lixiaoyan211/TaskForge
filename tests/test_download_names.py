from pathlib import Path

import pytest

from agentloop.presentation.downloads import named_download_path
from agentloop.storage import digest


def test_named_ui_cache_keeps_business_artifacts_and_same_names_separate(tmp_path):
    first, second = tmp_path / "first.xlsx", tmp_path / "second.xlsx"
    first.write_bytes(b"first immutable artifact")
    second.write_bytes(b"second immutable artifact")
    a = named_download_path(first, "dinner_groups.xlsx", digest(first), tmp_path / "cache")
    b = named_download_path(second, "dinner_groups.xlsx", digest(second), tmp_path / "cache")
    assert a != b and Path(a).name == Path(b).name == "dinner_groups.xlsx"
    assert Path(a).read_bytes() == first.read_bytes()
    assert Path(b).read_bytes() == second.read_bytes()
    assert first.name == "first.xlsx" and first.read_bytes() == b"first immutable artifact"
    Path(a).write_bytes(b"damaged disposable cache")
    assert Path(named_download_path(first, "dinner_groups.xlsx", digest(first), tmp_path / "cache")).read_bytes() == first.read_bytes()


def test_corrupt_source_cannot_be_exported_under_an_old_checksum(tmp_path):
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"original")
    checksum = digest(source)
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        named_download_path(source, "dinner_groups.xlsx", checksum, tmp_path / "cache")


@pytest.mark.parametrize("name", ["../escape.xlsx", "a/b.xlsx", "a\\b.xlsx", "", "."])
def test_display_name_cannot_escape_ui_cache(tmp_path, name):
    source = tmp_path / "file.xlsx"
    source.write_bytes(b"immutable")
    with pytest.raises(ValueError, match="display name"):
        named_download_path(source, name, digest(source), tmp_path / "cache")
