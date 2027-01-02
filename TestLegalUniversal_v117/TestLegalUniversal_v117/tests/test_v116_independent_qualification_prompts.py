import gov_instructions
import ib_instructions


def _combined_text(paths):
    return "\n".join(path.read_text(encoding="utf-8") for path in paths)


def test_government_modes_receive_independent_qualification_and_prosecutor_analysis():
    for mode in ("review", "decree"):
        paths = gov_instructions.paths_for_mode(mode)
        text = _combined_text(paths)

        assert any(path.name == "gov_common.txt" for path in paths)
        assert "указанная заявителем статья/квалификация — позиция стороны" in text
        assert "не копируй норму обращения автоматически" in text
        assert "Особо оцени наблюдения прокурора" in text
        assert "что принято или отклонено и почему" in text


def test_ib_modes_receive_independent_qualification_and_employee_analysis():
    for mode in ("ib_review", "ib_situation"):
        paths = ib_instructions.paths_for_ib(mode)
        text = _combined_text(paths)

        assert any(path.name == "ib_common.txt" for path in paths)
        assert "указанная им статья — сообщения/правовая версия" in text
        assert "не копируй статью жалобы автоматически" in text
        assert "Отдельно и с особым вниманием оцени наблюдения, доводы и решение сотрудника IB" in text
        assert "не считай позицию сотрудника доказательством сама по себе" in text
