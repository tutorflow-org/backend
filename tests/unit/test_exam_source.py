"""Структура источника, обязательные части и позиции ЕГЭ по русскому языку."""

import json
import wave
from dataclasses import replace
from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest

from app.modules.exams.domain import RUSSIAN, TEMPLATES, Question, invalid_positions
from app.modules.exams.import_bank import Review, checksum, presentation
from app.modules.exams.infrastructure.fipi import parse_page


def test_source_retains_common_text_and_drops_form_controls():
    html = """<div class="qblock"><p>Учебный текст</p></div>
    <div class="qblock" id="qA01234"><form><table>
    <tr><td class="cell_0"><script>лишнее</script>Вопрос</td></tr>
    <tr><td class="varinats-block"><table class="distractors-table"><tr><td>Вариант</td></tr></table></td></tr>
    <tr><td class="submit-block">Отправить</td></tr></table></form></div>
    <script>setQCount(1,1,10)</script>"""
    [result] = parse_page(html, 0)

    assert result.content == "Учебный текст\n\nВопрос\n\nВариант"
    assert result.passage

    with pytest.raises(ValueError):
        parse_page(html.replace("Вопрос", "Вопрос<img src='image.jpg'>"), 0)

    with pytest.raises(ValueError):
        parse_page(html, 1)


def test_complete_exam_requires_shared_source_and_every_position():
    def question(pos, group):
        return Question(
            uuid4(), "ABCDEF", "1", pos, "Условие", group, "https://fipi.ru", date(2026, 12, 30)
        )


    variant = [question(i, "a" if i < 4 else "b" if i > 22 else None) for i in range(1, 28)]

    assert sum(RUSSIAN.maxima) == 50
    assert invalid_positions(RUSSIAN, variant, True) == []
    assert invalid_positions(RUSSIAN, variant[:-1], True) == [27]
    assert invalid_positions(RUSSIAN, [question(1, "a"), question(2, "b")], False) == [1, 2]


def _page(content):
    return f"""<div class="qblock" id="qB12345"><form><div class="cell_0">{content}</div>
    </form></div><script>setQCount(1,1,10)</script>"""


def test_verified_media_keeps_order_and_changes_checksum():
    page = _page(r"""Найдите <span class="katex"><math><semantics><annotation encoding="application/x-tex">\frac{a}{b}</annotation></semantics></math><span class="katex-html">лишнее</span></span>.
    <img src="diagram.svg"><table><tr><th>Код</th><th>Цена</th></tr><tr><td>А</td><td>2</td></tr></table>""")
    svg = b'<svg viewBox="0 0 5 5"><circle cx="2" cy="3" r="1"/></svg>'
    [first] = parse_page(page, 0, {"diagram.svg": svg})
    [second] = parse_page(page, 0, {"diagram.svg": svg.replace(b'cy="3"', b'cy="4"')})

    assert first.content == r"Найдите $\frac{a}{b}$."
    assert first.media[0]["kind"] == "image"
    assert first.media[0]["value"].startswith("data:image/svg+xml;base64,")
    assert json.loads(first.media[1]["value"]) == [["Код", "Цена"], ["А", "2"]]
    assert checksum(first) != checksum(second)


@pytest.mark.parametrize(
    "body",
    [
        "<img src='../photo.jpg'>",
        "<img src='https://fipi.ru/asset.png'>",
        "<svg><script>alert()</script></svg>",
        "<svg><path onload='x()' d='M1,1'/></svg>",
        "<math><mrow>x</mrow></math>",
        "<table><tr><td rowspan='2'>1</td></tr></table>",
        "<audio src='broken.wav'></audio>",
    ],
    ids=["path", "external", "script", "handler", "formula", "merged", "recording"],
)
def test_unsupported_content_cannot_silently_change_condition(body):
    with pytest.raises(ValueError):
        parse_page(_page("Вопрос " + body), 0, {"broken.wav": b"bad"})


def test_audio_in_reviewed_essay_requires_local_wav():
    data = BytesIO()

    with wave.open(data, "wb") as track:
        track.setnchannels(1)
        track.setsampwidth(1)
        track.setframerate(8000)
        track.writeframes(b"\x80" * 800)

    [row] = parse_page(
        _page('Послушайте запись.<audio src="recording.wav"></audio>'),
        0,
        {"recording.wav": data.getvalue()},
    )
    raw = {
        "template": "oge-ru",
        "revision": "1",
        "source": "https://oge.fipi.ru/bank/",
        "basis": "Учебная фикстура",
        "entries": [{"code": row.code, "position": 1, "sha256": checksum(row), "mode": "free"}],
    }
    review = Review.model_validate(raw)
    result = presentation(row, review.entries[0], review)

    assert result["media"][0]["value"].startswith("data:audio/wav;base64,")
    assert "print_allowed" not in result

    with pytest.raises(ValueError):
        presentation(replace(row, media=()), review.entries[0], review)


def test_shared_diagrams_must_match():
    def question(pos, diagram):
        return Question(
            uuid4(),
            "ABCDEF",
            "1",
            pos,
            "Текст",
            "План",
            "https://oge.fipi.ru/bank/",
            date(2026, 12, 30),
            "oge-math",
            {"media": [{"kind": "image", "value": diagram}], "shared_count": 1},
        )


    assert invalid_positions(
        TEMPLATES["oge-math"], [question(1, "A"), question(2, "B")], False
    ) == [1, 2]
    assert (
        invalid_positions(TEMPLATES["oge-math"], [question(1, "A"), question(2, "A")], False) == []
    )


@pytest.mark.parametrize(
    "entry",
    [
        {"position": 20, "mode": "number"},
        {"position": 18, "mode": "free", "keys": ["1"]},
        {"position": 1, "mode": "pairs", "list": ["a", "b"], "pairs": ["A", "Б"], "keys": ["13"]},
        {"position": 2, "mode": "number", "themes": ["A"]},
    ],
    ids=["index", "manual", "key", "theme"],
)
def test_manifest_rejects_mismatched_metadata(entry):
    with pytest.raises(ValueError):
        Review.model_validate(
            {
                "template": "math-profile",
                "revision": "v1",
                "source": "https://ege.fipi.ru/",
                "basis": "Учебная фикстура",
                "entries": [{"code": "ABC123", "sha256": "a" * 64, **entry}],
            }
        )
