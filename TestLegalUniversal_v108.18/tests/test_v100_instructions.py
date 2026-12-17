from pathlib import Path
import re
import zipfile

import instructions

ROOT = Path(__file__).resolve().parents[1]
INS = ROOT / "data" / "instructions"


def names(paths):
    return [Path(path).name for path in paths]


def test_iad_and_id_get_only_family_common_and_selected_department():
    assert names(instructions.paths_for(instructions.SECTION_LSPD)) == [
        instructions.IAD_COMMON_FILE,
        instructions.IAD_DEPARTMENT_FILES[instructions.SECTION_LSPD],
    ]
    assert names(instructions.paths_for(instructions.SECTION_SHERIFF)) == [
        instructions.IAD_COMMON_FILE,
        instructions.IAD_DEPARTMENT_FILES[instructions.SECTION_SHERIFF],
    ]
    assert names(instructions.paths_for(instructions.SECTION_FIB)) == [
        instructions.IAD_COMMON_FILE,
        instructions.IAD_DEPARTMENT_FILES[instructions.SECTION_FIB],
    ]


def test_government_mode_and_internal_stage_routing_are_pinned():
    for mode, own_file in instructions.GOVERNMENT_MODE_FILES.items():
        record = {"kind": "document", "document_kind": "gov",
                  "mode": mode, "section": instructions.SECTION_GOVERNMENT,
                  "node_kind": "internal-stage"}
        assert names(instructions.paths_for_record(record)) == [
            instructions.GOVERNMENT_COMMON_FILE, own_file,
        ]


def test_government_instructions_do_not_mix_modes():
    common = (INS / instructions.GOVERNMENT_COMMON_FILE).read_text(encoding="utf-8").casefold()
    review = (INS / instructions.GOVERNMENT_MODE_FILES["review"]).read_text(encoding="utf-8").casefold()
    decree = (INS / instructions.GOVERNMENT_MODE_FILES["decree"]).read_text(encoding="utf-8").casefold()
    assert "обращение сотрудника" not in common
    assert "ситуация, самостоятельно описанной прокурором" not in common
    assert "ситуации прокурором" not in review
    assert "обращение сотрудника" not in decree
    assert "итогового дела" in review and "итогового дела" in decree


def test_government_modes_keep_current_step_routes_and_exact_response_blocks():
    common = (INS / instructions.GOVERNMENT_COMMON_FILE).read_text(encoding="utf-8")
    review = (INS / instructions.GOVERNMENT_MODE_FILES["review"]).read_text(encoding="utf-8")
    situation = (INS / instructions.GOVERNMENT_MODE_FILES["decree"]).read_text(encoding="utf-8")

    # Shared flat numbering and workflow markers stay in the common attachment,
    # while each mode keeps its own decision route and output contract.
    for marker in ("===ЦЕПОЧКИ ЭТАПА 2===", "===УТОЧНЕНИЕ ЭТАПА===",
                   "===КОНЕЦ УТОЧНЕНИЯ===",
                   "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ",
                   "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ"):
        assert marker in common
    assert "===КОНЕЦ ОТВЕТА===" in review
    assert "===КОНЕЦ ОТВЕТА===" in situation
    assert "ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)" in review
    assert "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (ШАГ N) — ДОКУМЕНТ" in review
    assert "ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ №" in review
    assert "ОДНА СКВОЗНАЯ ЦЕПОЧКА ДЛЯ ВСЕГО ДЕЛА" in common
    assert "каждый шаг — отдельная строка с обязательным номером" in common
    assert "нумерация внутри каждого варианта начинается с 1" in common
    assert "каждая строка содержит название постановления" in common
    assert "вид деятельности (что фактически делает сотрудник" in common
    assert "Шаг 1» —\nописание ситуации прокурором" in situation
    assert "«Шаг 2»" in situation
    assert "Цепочка режима по ситуации начинается с постановлений по существу" in situation
    assert "итоговое «Дело»" in situation
    assert "приёма обращения НЕТ" in situation
    assert "Описание ситуации.txt" in situation


def test_instruction_files_contain_no_audit_or_diagnostic_postmortems():
    active = [*instructions.IAD_DEPARTMENT_FILES.values(), instructions.IAD_COMMON_FILE,
              instructions.GOVERNMENT_COMMON_FILE, *instructions.GOVERNMENT_MODE_FILES.values(),
              instructions.OGP_APPEAL_FILE, instructions.IB_COMMON_FILE,
              *instructions.IB_MODE_FILES.values()]
    forbidden = ("gov.clarify.", "ui.gov.", ".7z",
                 "все шести постановлениях", "клиент не разобрал",
                 "перенесено из слоя", "промта 1.54", "слоя [7]")
    for name in active:
        text = (INS / name).read_text(encoding="utf-8").casefold()
        for trace in forbidden:
            assert trace not in text, f"{name} contains diagnostic trace: {trace}"


def test_ogp_is_standalone_and_ib_instruction_is_attached_to_ib_routes():
    assert names(instructions.paths_for_action("appeal_ogp")) == [
        instructions.OGP_APPEAL_FILE,
    ]
    assert names(instructions.paths_for_record({
        "action": "appeal_ogp", "mode": "review",
        "section": instructions.SECTION_GOVERNMENT,
    })) == [instructions.OGP_APPEAL_FILE]
    assert names(instructions.paths_for_action("ib_decree")) == [
        instructions.IB_COMMON_FILE, instructions.IB_MODE_FILES["ib_situation"]]
    assert names(instructions.paths_for_mode("ib_review")) == [
        instructions.IB_COMMON_FILE, instructions.IB_MODE_FILES["ib_review"]]
    assert names(instructions.paths_for_mode("ib_situation")) == [
        instructions.IB_COMMON_FILE, instructions.IB_MODE_FILES["ib_situation"]]
    assert not (INS / "ib.txt").exists()


def test_active_instruction_files_use_pdf_as_only_law_source_and_no_citations():
    active = [instructions.IAD_COMMON_FILE, *instructions.IAD_DEPARTMENT_FILES.values(),
              instructions.GOVERNMENT_COMMON_FILE, *instructions.GOVERNMENT_MODE_FILES.values(),
              instructions.OGP_APPEAL_FILE]
    concrete_citation = re.compile(
        r"\b(?:ст(?:атья|\.)\s*\d+|ч(?:асть|\.)\s*\d+|пункт\s*\d+\s*ст)",
        re.IGNORECASE,
    )
    for name in active:
        text = (INS / name).read_text(encoding="utf-8")
        assert not concrete_citation.search(text), name
    for name in (instructions.IAD_COMMON_FILE, instructions.GOVERNMENT_COMMON_FILE,
                 instructions.OGP_APPEAL_FILE):
        text = (INS / name).read_text(encoding="utf-8").casefold()
        assert "единственный источник" in text, name
    assert "статья X, часть Y" in (INS / instructions.IAD_COMMON_FILE).read_text(
        encoding="utf-8")


def test_v99_instruction_logic_and_examples_are_distributed_without_loss():
    common = (INS / instructions.GOVERNMENT_COMMON_FILE).read_text(encoding="utf-8")
    review = (INS / instructions.GOVERNMENT_MODE_FILES["review"]).read_text(encoding="utf-8")
    decree = (INS / instructions.GOVERNMENT_MODE_FILES["decree"]).read_text(encoding="utf-8")
    iad = (INS / instructions.IAD_COMMON_FILE).read_text(encoding="utf-8")
    ogp = (INS / instructions.OGP_APPEAL_FILE).read_text(encoding="utf-8")
    ib_common = (INS / instructions.IB_COMMON_FILE).read_text(encoding="utf-8")
    ib_review = (INS / instructions.IB_MODE_FILES["ib_review"]).read_text(encoding="utf-8")
    ib_situation = (INS / instructions.IB_MODE_FILES["ib_situation"]).read_text(encoding="utf-8")

    # Common flow retains flat steps, original request headers, exact markers,
    # unlimited non-repeating clarification rounds, and chain recalibration.
    for keyword in (
        "ОДНА СКВОЗНАЯ ЦЕПОЧКА ДЛЯ ВСЕГО ДЕЛА",
        "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА N",
        "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ",
        "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ",
        "===ЦЕПОЧКИ ЭТАПА 2===",
        "===УТОЧНЕНИЕ ЭТАПА===",
        "ПОВТОР ВОПРОСОВ ЗАПРЕЩЁН",
        "ОСТАВИТЬ В ПРОИЗВОДСТВЕ ОФИСА ГЕНЕРАЛЬНОГО ПРОКУРОРА",
    ):
        assert keyword in common

    # The two Government modes preserve their own forms and decision sequences.
    for keyword in (
        "«От:», «В:»",
        "ОБСТОЯТЕЛЬСТВА, УСТАНОВЛЕННЫЕ ПРОКУРОРОМ",
        "ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ №",
        "Правовая оценка действий:",
        "СТАТЬИ ОБВИНЕНИЯ:",
        "AR — Access to Raid",
        "Сведений достаточно: уточнение не требуется",
    ):
        assert keyword in review
    for keyword in (
        "Описание ситуации.txt",
        "ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ",
        "цепочки постановлений между маркерами цепочек",
        "приёма обращения НЕТ",
    ):
        assert keyword in decree

    # The IAD/ID schema and OGP BB-form remain distinct from Government modes.
    for keyword in (
        "Ведомство:", "Подразделение:", "Нормативное основание:",
        "Взыскание:", "Обстоятельства:", "УСТАНОВИЛ:", "ПОСТАНОВИЛ:",
    ):
        assert keyword in iad
    assert "===ОБРАЩЕНИЕ BB===" in ogp
    assert "===КОНЕЦ ОБРАЩЕНИЯ===" in ogp
    assert "единственный источник" in ib_common
    assert "официальной передачи" in ib_common
    assert "повторное ходатайство" in ib_review
    # The safeguard is common to both IB modes, rather than duplicated only
    # in the situation-specific instruction.
    assert "первичная проверка формы/маршрута" in ib_common
    assert "Не возбуждай дело автоматически" in ib_common
    assert "Сотрудник IB" in ib_common
    assert names(instructions.paths_for_ib()) == [
        instructions.IB_COMMON_FILE, instructions.IB_MODE_FILES["ib_review"]]


def test_ib_mode_source_selection_is_independent_from_legacy_release_archives():
    assert names(instructions.paths_for_mode("ib_review")) == [
        instructions.IB_COMMON_FILE, instructions.IB_MODE_FILES["ib_review"]]
    assert names(instructions.paths_for_mode("ib_situation")) == [
        instructions.IB_COMMON_FILE, instructions.IB_MODE_FILES["ib_situation"]]
    ib_common = (INS / instructions.IB_COMMON_FILE).read_text(encoding="utf-8")
    ib_situation = (INS / instructions.IB_MODE_FILES["ib_situation"]).read_text(encoding="utf-8")
    assert "INTELLIGENCE BRANCH" in ib_common
    assert "Постановление по ситуации" in ib_situation


def test_menu_request_composer_stays_file_only_including_ogp():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = source.split("def _on_appeal_ogp_requested", 1)[1].split(
        "def _apply_appeal_ogp", 1)[0]
    assert "request_path, request_body=body" in handler
    assert "self.instruction_paths = instr.paths_for_ogp_appeal()" in handler
    assert "text_inserted=False" in handler
    assert "fill_composer" not in handler
    assert "send_message" not in handler
    assert "self._auto_send_document_request()" in source
    pending = source.split("def _try_send_pending", 1)[1].split(
        "def _on_pending_send_done", 1)[0]
    assert "_send_document_attachments" in pending
    sender = source.split("def _send_document_attachments", 1)[1].split(
        "def _try_send_pending", 1)[0]
    assert "JS_DOCUMENT_SEND_COORDS" in sender
    assert '"Input.dispatchMouseEvent"' in sender
    assert "attachment_count_gate" in sender
    assert "_confirm_automatic_send" not in sender
    assert "user_action_required=False" in pending
    assert "_send_button_ready(state)" in pending
    assert "Input.insertText" not in pending
