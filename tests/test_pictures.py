"""Picture descriptions (off by default) through a stand-in OpenAI style vision server."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from docx import Document
from docx.shared import Inches
from PIL import Image
from pptx import Presentation
from pptx.util import Inches as SlideInches

from doc_extract import ExtractionError, Settings, cli, extract
from doc_extract.page_scores import score_settings
from doc_extract.reader import _check_pictures, build_converter
from doc_extract.settings import DEFAULT_PICTURE_PROMPT, chat_url

DESCRIPTION = "A bar chart of sales by quarter."


class VisionServer:
    """Answers chat completion requests like vLLM, or fails every one when `fail` is set."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = False
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                server.calls.append(
                    {"path": self.path, "body": body, "auth": self.headers.get("Authorization")}
                )
                if server.fail:
                    self.send_response(500)
                    self.end_headers()
                    return
                answer = json.dumps(
                    {
                        "id": "1",
                        "object": "chat.completion",
                        "created": 0,
                        "model": body.get("model"),
                        "choices": [
                            {
                                "index": 0,
                                "finish_reason": "stop",
                                "message": {"role": "assistant", "content": DESCRIPTION},
                            }
                        ],
                        "usage": {"prompt_tokens": 1, "completion_tokens": 7, "total_tokens": 8},
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args: object) -> None:
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def vision() -> Iterator[VisionServer]:
    server = VisionServer()
    yield server
    server.httpd.shutdown()
    server.httpd.server_close()


def describe(server: VisionServer, **extra: Any) -> Settings:
    return Settings(
        device="cpu",
        pictures="describe",
        picture_url=server.url,
        picture_model="vision-model",
        picture_timeout=5,
        **extra,
    )


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    path = tmp_path / "chart.png"
    Image.new("RGB", (400, 300), "steelblue").save(path)
    return path


@pytest.fixture
def docx_with_picture(tmp_path: Path, picture: Path) -> Path:
    path = tmp_path / "report.docx"
    doc = Document()
    doc.add_paragraph("Before the chart.")
    doc.add_picture(str(picture), width=Inches(4))
    doc.add_paragraph("After the chart.")
    doc.save(str(path))
    return path


@pytest.fixture
def pptx_with_picture(tmp_path: Path, picture: Path) -> Path:
    path = tmp_path / "deck.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Quarterly sales"
    slide.shapes.add_picture(str(picture), SlideInches(1), SlideInches(2), SlideInches(6))
    deck.save(str(path))
    return path


def test_pictures_are_off_by_default(docx_with_picture: Path) -> None:
    result = extract(docx_with_picture, Settings(device="cpu"))
    assert Settings().pictures == "off"
    assert result.pictures == ()
    assert result.to_dict()["pictures"] == []
    assert DESCRIPTION not in result.markdown()


def test_word_pictures_are_described(docx_with_picture: Path, vision: VisionServer) -> None:
    result = extract(docx_with_picture, describe(vision, picture_key="secret"))
    assert result.status == "success"
    assert result.warnings == ()
    [found] = result.pictures
    assert found.text == DESCRIPTION
    assert found.model == "vision-model"
    assert found.page is None  # Docling gives Word files no pages
    assert DESCRIPTION in result.markdown()
    data = result.to_dict()
    assert data["pictures"][0]["text"] == DESCRIPTION
    assert data["record"]["settings"]["pictures"] == "describe"
    assert data["record"]["settings"]["picture_key"] == "set"
    assert "secret" not in json.dumps(data)
    [call] = vision.calls
    assert call["path"] == "/v1/chat/completions"
    assert call["body"]["model"] == "vision-model"
    assert call["auth"] == "Bearer secret"


def test_powerpoint_pictures_are_described(pptx_with_picture: Path, vision: VisionServer) -> None:
    result = extract(pptx_with_picture, describe(vision))
    [found] = result.pictures
    assert (found.page, found.text) == (1, DESCRIPTION)
    assert vision.calls[0]["auth"] is None


def test_a_failed_description_keeps_the_file(docx_with_picture: Path, vision: VisionServer) -> None:
    vision.fail = True
    result = extract(docx_with_picture, describe(vision))
    assert result.status == "success"
    assert result.pictures == ()
    [warning] = result.warnings
    assert "1 picture(s) could not be described by vision-model" in warning
    assert "After the chart." in result.markdown()
    assert result.document.pictures[0].meta.description is None


def test_check_pictures_skips_undescribed_pictures_and_lists_at_most_five() -> None:
    settings = Settings(pictures="describe", picture_url="http://vllm:8000/v1", picture_model="m")

    def picture(n: int, text: str | None) -> Any:
        description = None if text is None else SimpleNamespace(text=text, created_by="")
        return SimpleNamespace(
            self_ref=f"#/pictures/{n}", meta=SimpleNamespace(description=description)
        )

    small = picture(0, None)  # skipped as too small: no description and no warning
    failed = [picture(n, "") for n in range(1, 8)]
    good = picture(9, "words")
    document = SimpleNamespace(pictures=[small, *failed, good, SimpleNamespace(meta=None)])
    [warning] = _check_pictures(document, settings)
    assert warning.startswith("7 picture(s)")
    assert "#/pictures/5, ..." in warning
    assert good.meta.description.created_by == "m"
    assert _check_pictures(document, Settings()) == []


def test_build_converter_sets_picture_options_for_every_format(vision: VisionServer) -> None:
    from docling.datamodel.base_models import InputFormat

    converter = build_converter(describe(vision, picture_key="k", picture_min_area=0.1), "cpu")
    for kind in (InputFormat.PDF, InputFormat.IMAGE, InputFormat.DOCX, InputFormat.PPTX):
        options = converter.format_to_options[kind].pipeline_options
        assert options.do_picture_description
        assert options.enable_remote_services
        api = options.picture_description_options
        assert str(api.url) == vision.url + "/chat/completions"
        assert api.params == {"model": "vision-model"}
        assert api.headers == {"Authorization": "Bearer k"}
        assert api.picture_area_threshold == 0.1
        assert api.prompt == DEFAULT_PICTURE_PROMPT
    plain = build_converter(Settings(device="cpu"), "cpu")
    for kind in (InputFormat.PDF, InputFormat.DOCX):
        options = plain.format_to_options[kind].pipeline_options
        assert not options.do_picture_description
        assert not options.enable_remote_services


def test_picture_settings_from_env() -> None:
    settings = Settings.from_env(
        {
            "DOC_EXTRACT_PICTURES": "Describe",
            "DOC_EXTRACT_PICTURE_URL": "https://vllm.example/v1/",
            "DOC_EXTRACT_PICTURE_MODEL": "qwen",
            "DOC_EXTRACT_PICTURE_KEY": "k",
            "DOC_EXTRACT_PICTURE_PROMPT": "Say what it is.",
            "DOC_EXTRACT_PICTURE_TIMEOUT": "30",
            "DOC_EXTRACT_PICTURE_MIN_AREA": "0.2",
        }
    )
    assert settings.pictures == "describe"
    assert settings.picture_url == "https://vllm.example/v1/chat/completions"
    assert (settings.picture_model, settings.picture_key) == ("qwen", "k")
    assert settings.picture_prompt == "Say what it is."
    assert (settings.picture_timeout, settings.picture_min_area) == (30.0, 0.2)
    assert "picture_key" not in repr(settings)
    assert Settings.from_env({}).pictures == "off"


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"DOC_EXTRACT_PICTURES": "ocr"}, "must be off or describe"),
        ({"DOC_EXTRACT_PICTURES": "describe"}, "needs DOC_EXTRACT_PICTURE_URL"),
        (
            {"DOC_EXTRACT_PICTURES": "describe", "DOC_EXTRACT_PICTURE_URL": "vllm:8000"},
            "needs DOC_EXTRACT_PICTURE_URL",
        ),
        (
            {
                "DOC_EXTRACT_PICTURES": "describe",
                "DOC_EXTRACT_PICTURE_URL": "ftp://vllm/v1",
                "DOC_EXTRACT_PICTURE_MODEL": "m",
            },
            "http or https",
        ),
        ({"DOC_EXTRACT_PICTURE_TIMEOUT": "soon"}, "number of seconds"),
        ({"DOC_EXTRACT_PICTURE_TIMEOUT": "0"}, "more than 0"),
        ({"DOC_EXTRACT_PICTURE_MIN_AREA": "2"}, "from 0 to 1"),
        ({"DOC_EXTRACT_PICTURE_MIN_AREA": "big"}, "from 0 to 1"),
    ],
)
def test_bad_picture_settings(env: dict[str, str], message: str) -> None:
    with pytest.raises(ExtractionError, match=message):
        Settings.from_env(env)


def test_chat_url_keeps_a_full_address() -> None:
    url = "http://vllm:8000/v1/chat/completions"
    assert chat_url(url) == url
    assert chat_url("http://vllm:8000/v1") == url


def test_page_scores_turn_pictures_off() -> None:
    settings = Settings(pictures="describe", picture_url="http://v/v1", picture_model="m")
    assert score_settings(settings).pictures == "off"


def test_cli_pictures_flag(
    docx_with_picture: Path,
    vision: VisionServer,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOC_EXTRACT_PICTURE_URL", vision.url)
    monkeypatch.setenv("DOC_EXTRACT_PICTURE_MODEL", "vision-model")
    assert cli.main([str(docx_with_picture), "--device", "cpu", "--pictures", "describe"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["pictures"][0]["text"] == DESCRIPTION
