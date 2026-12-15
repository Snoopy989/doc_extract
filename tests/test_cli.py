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
        "doc_extract.reader.probe_gpu", lambda: device.GpuProbe(False, "no GPU here")
    )
    assert cli.main([str(sample_docx), "--device", "gpu"]) == 1
    assert "no GPU here" in capsys.readouterr().err


def test_a_flag_replaces_a_bad_environment_value(
    sample_docx: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOC_EXTRACT_DEVICE", "cuda")  # not a valid value
    assert cli.main([str(sample_docx), "--device", "cpu"]) == 0
    assert json.loads(capsys.readouterr().out)["record"]["device"] == "cpu"
    assert cli.main([str(sample_docx)]) == 1  # without the flag the bad value is reported
    assert "DOC_EXTRACT_DEVICE" in capsys.readouterr().err


def test_ocr_can_be_switched_off_by_the_environment(
    sample_docx: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOC_EXTRACT_OCR", "false")
    assert cli.main([str(sample_docx), "--device", "cpu"]) == 0
    assert json.loads(capsys.readouterr().out)["record"]["settings"]["do_ocr"] is False


def test_cli_merged_flag(sample_docx: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # A Word file has no retried pages, so the merged document is the document itself.
    assert cli.main([str(sample_docx), "--device", "cpu", "--markdown", "--merged"]) == 0
    assert "A Title" in capsys.readouterr().out
    assert cli.main([str(sample_docx), "--device", "cpu", "--full", "--merged"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "document" in data
    assert "replacement_documents" not in data
