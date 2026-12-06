from __future__ import annotations

import json
from pathlib import Path

import pytest

from doc_extract import cli


def test_cli_prints_a_summary(sample_docx: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([str(sample_docx), "--device", "cpu"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["file_type"] == "docx"
    assert "document" not in data
    assert data["record"]["device"] == "cpu"


def test_cli_full_and_markdown(
    sample_docx: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        cli.main([str(sample_docx), "--device", "cpu", "--full", "--model-cache", str(tmp_path)])
        == 0
    )
    assert "document" in json.loads(capsys.readouterr().out)
    assert cli.main([str(sample_docx), "--device", "cpu", "--markdown"]) == 0
    assert "A Title" in capsys.readouterr().out


def test_cli_reports_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([str(tmp_path / "missing.pdf"), "--device", "cpu"]) == 1
    assert "No such file" in capsys.readouterr().err


def test_cli_gpu_without_a_gpu_exits_with_the_structured_error(
    sample_docx: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from doc_extract import device

    monkeypatch.setattr(
        "doc_extract.reader.probe_cuda", lambda: device.GpuProbe(False, "no GPU here")
    )
    assert cli.main([str(sample_docx), "--device", "gpu"]) == 1
    assert "no GPU here" in capsys.readouterr().err
