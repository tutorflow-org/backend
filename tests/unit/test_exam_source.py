"""Структура источника, обязательные части и позиции ЕГЭ по русскому языку."""

from datetime import date
from uuid import uuid4

import pytest

from app.modules.exams.domain import RUSSIAN, Question, invalid_positions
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
