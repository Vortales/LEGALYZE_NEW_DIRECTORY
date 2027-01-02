import dossier
import gov_case
import gov_modes
import production_cases
import production_registry


def _final_fields(decisions="Итог", *, indictment="", charges="Правовые нормы",
                  materials="Материал A: https://example.invalid/a"):
    return {
        "number": "DJA-27122026MN-01",
        "directed": "Офис Генерального прокурора",
        "date": "27.12.2026",
        "defendants": "Участник A — подтверждённый статус",
        "general": "Подтверждённые общие сведения",
        "preamble": "Преамбула",
        "course": "Установленные обстоятельства",
        "legal": "Правовая оценка по самостоятельным ветвям",
        "decisions": decisions,
        "indictment": indictment,
        "charges": charges,
        "materials": materials,
        "author": "Прокурор; 27.12.2026; A. B.",
        "materials_links": dossier.collect_links(materials),
    }


def test_final_dossier_request_has_conditional_criminal_section_and_branch_contract():
    case = gov_case.GovCase(number="7", appeal_raw="Source facts")
    case.mode = gov_modes.MODE_REVIEW
    branch_context = (
        "СВЯЗАННЫЕ САМОСТОЯТЕЛЬНЫЕ ПРОИЗВОДСТВА\n"
        "УГОЛОВНОЕ DJA-27122026MN-02-УГ\n"
        "АДМИНИСТРАТИВНОЕ DJA-27122026MN-03-АД"
    )
    base = dict(case=case, prosecutor="М.Н.", number="DJA-27122026MN-01",
                mode=gov_modes.MODE_REVIEW, production_context=branch_context)
    request_admin_or_unready = dossier.dossier_request(**base)
    assert "Номер делопроизводства: DJA-27122026MN-01" in request_admin_or_unready
    assert "УГОЛОВНОЕ DJA-27122026MN-02-УГ" in request_admin_or_unready
    assert "АДМИНИСТРАТИВНОЕ DJA-27122026MN-03-АД" in request_admin_or_unready
    assert "Сохраняй уголовную и административную ветви раздельно" in request_admin_or_unready
    assert "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ:" in request_admin_or_unready
    assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:" not in request_admin_or_unready
    assert "VI. ДОКАЗАТЕЛЬСТВА:" in request_admin_or_unready
    assert "не создавай протокол или иной аналог" in request_admin_or_unready

    ready = dossier.dossier_request(**base, criminal_indictment_ready=True)
    assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:" in ready
    assert "VII. ДОКАЗАТЕЛЬСТВА:" in ready
    assert "УТВЕРЖДАЮ" in ready
    assert "подразделом IV" in ready
    assert "фактически приложенных к текущему делу, включая дополнительные PDF" in ready
    assert "пункт, часть, статья, точное название акта" in ready


def test_dossier_destination_defaults_to_ogp_but_keeps_ib_route_separate():
    government = gov_case.GovCase(number="9", mode=gov_modes.MODE_REVIEW)
    default = dossier.destination_lines(government)
    assert len(default) == 1
    assert "Офис Генерального прокурора штата Сан-Андреас" in default[0]
    explicit = dossier.destination_lines(
        government, "Верховный суд штата Сан-Андреас")
    assert "Верховный суд штата Сан-Андреас" in explicit[0]

    ib = gov_case.GovCase(number="10", mode=gov_modes.MODE_IB_REVIEW)
    assert dossier.destination_lines(ib) == []


def test_ib_request_uses_ib_roles_while_sharing_the_chapter_contract():
    case = gov_case.GovCase(number="8", appeal_raw="IB source facts")
    case.mode = gov_modes.MODE_IB_REVIEW
    request = dossier.dossier_request(
        case, "Employee Name", number="DJA-27122026MN-02",
        mode=gov_modes.MODE_IB_REVIEW,
        criminal_indictment_ready=True)
    assert "Сотрудник IB: Employee Name" in request
    assert "Прокурор: Employee Name" not in request
    assert "ОБРАЩЕНИЕ IB:" in request
    assert "уполномоченного составителя IB" in request
    assert "Разработал: <должность и имя сотрудника IB; дата; подпись>" in request
    assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:" in request
    assert "VII. ДОКАЗАТЕЛЬСТВА:" in request


def test_parser_and_renderer_keep_v5_decisions_separate_from_criminal_conclusion():
    block = """===ДЕЛО===
Номер делопроизводства: DJA-27122026MN-01
Лица, в отношении которых ведутся производства: А. Б. — административная ветвь
I. ОБЩИЕ СВЕДЕНИЯ: подтверждённые сведения
II. ПРЕАМБУЛА: вводная часть
III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА: установленные факты
IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ: правовая оценка
КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ: административная норма отдельно
V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ: статус ветвей
VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ: УТВЕРЖДАЮ: уполномоченное лицо; обвинение
VII. ДОКАЗАТЕЛЬСТВА:
===КОНЕЦ ДЕЛА==="""
    fields = dossier.parse_dossier(block)
    assert fields["decisions"] == "статус ветвей"
    assert fields["indictment"] == "УТВЕРЖДАЮ: уполномоченное лицо; обвинение"
    assert "административная норма отдельно" in fields["charges"]
    assert fields["materials"] == ""

    fields.update(_final_fields(
        decisions=fields["decisions"], indictment=fields["indictment"],
        charges=fields["charges"], materials="Экспонат: https://example.invalid/e"))
    rendered = dossier.dossier_html(fields, "7", gov_modes.MODE_REVIEW)
    assert rendered.index("IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ") < rendered.index(
        "КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ")
    assert rendered.index("V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ") < rendered.index(
        "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ")
    assert rendered.index("VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ") < rendered.index(
        "VII. ДОКАЗАТЕЛЬСТВА")
    assert "УТВЕРЖДАЮ" in rendered


def test_admin_layout_has_no_indictment_or_numbering_gap():
    fields = _final_fields(indictment="", charges="Административная норма")
    rendered = dossier.dossier_html(fields, "7", gov_modes.MODE_REVIEW)
    assert "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ" in rendered
    assert "КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ" in rendered
    assert "VI. ДОКАЗАТЕЛЬСТВА" in rendered
    assert "VII. ДОКАЗАТЕЛЬСТВА" not in rendered
    assert "ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ" not in rendered
    assert "ПРОТОКОЛ ОБ АДМИНИСТРАТИВНОМ ПРАВОНАРУШЕНИИ" not in rendered


def test_mixed_layout_keeps_decisions_per_branch_and_only_one_criminal_chapter():
    fields = _final_fields(
        decisions=("Уголовная ветвь — DJA-УГ, закрыта.\n"
                   "Административная ветвь — DJA-АД, производство не возбуждено."),
        indictment="УТВЕРЖДАЮ:\nОбвинение только по уголовной ветви.",
        charges=("Уголовная ветвь: подтверждённая норма.\n"
                 "Административная ветвь: подтверждённая норма."))
    rendered = dossier.dossier_html(fields, "7", gov_modes.MODE_REVIEW)
    assert "Уголовная ветвь — DJA-УГ" in rendered
    assert "Административная ветвь — DJA-АД" in rendered
    assert "Обвинение только по уголовной ветви" in rendered
    assert "VII. ДОКАЗАТЕЛЬСТВА" in rendered
    assert "VIII." not in rendered


def test_legacy_v114_stored_fields_and_ai_alias_render_neutrally():
    old_fields = {
        "number": "DJA-27122026MN-01",
        "general": "Орган",
        "preamble": "Вводная часть",
        "course": "Факты",
        "legal": "Оценка",
        "indictment": "старый нейтральный текст решений",
        "materials": "Документ: https://example.invalid/doc",
    }
    rendered_old = dossier.dossier_html(old_fields, "1", gov_modes.MODE_REVIEW)
    assert "старый нейтральный текст решений" in rendered_old
    assert "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ" in rendered_old
    assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ" not in rendered_old
    assert "VI. ДОКАЗАТЕЛЬСТВА" in rendered_old

    legacy_block = """===ДЕЛО===
V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ: текст старого раздела решений
VI. МАТЕРИАЛЫ ДЕЛА: старый материал
===КОНЕЦ ДЕЛА==="""
    parsed = dossier.parse_dossier(legacy_block)
    assert parsed["decisions"] == "текст старого раздела решений"
    assert parsed["indictment"] == ""
    assert parsed["materials"] == "старый материал"


def test_final_dossier_uses_same_section_contract_for_government_and_ib_modes():
    fields = _final_fields(indictment="УТВЕРЖДАЮ: подпись")
    gov_html = dossier.dossier_html(fields, "1", gov_modes.MODE_REVIEW)
    ib_html = dossier.dossier_html(fields, "1", gov_modes.MODE_IB_REVIEW)
    for rendered in (gov_html, ib_html):
        assert "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ" in rendered
        assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ" in rendered
        assert "VII. ДОКАЗАТЕЛЬСТВА" in rendered
    assert "OFFICE OF THE ATTORNEY GENERAL" in gov_html
    assert "INTELLIGENCE BRANCH" in ib_html


def test_indictment_requires_verified_closed_criminal_record_and_explicit_readiness():
    source = gov_case.GovCase(number="1", appeal_raw="Source")
    source.mode = gov_modes.MODE_IB_REVIEW
    branch = production_cases.ProductionCase(
        production_id="criminal-1", production_type=production_registry.CRIMINAL,
        source_case_id="1", source_episode_id="IB-0001-1", route="ib_review",
        mode=gov_modes.MODE_IB_REVIEW,
        production_number="DJA-27122026MN-01-УГ")
    branch.status = production_cases.STATUS_CLOSED
    branch.closure_reason = "investigation finished"
    branch.closure_basis = {"source": "attached PDF", "citation": "Art. 1",
                            "rule": "confirmed rule"}
    branch.documents = [{"id": "closure-1", "kind": "closure", "status": "issued"}]
    branch.start_confirmations = {"closure_confirmations": {
        "user_confirmed": True, "competence_confirmed": True,
        "procedure_confirmed": True}}
    source.production_refs = [{
        "production_id": branch.production_id,
        "production_type": production_registry.CRIMINAL,
        "production_number": branch.production_number,
        "source_episode_id": branch.source_episode_id,
        "route": branch.route,
        "mode": branch.mode,
    }]

    class Store:
        def load(self, production_id):
            return branch if production_id == branch.production_id else None

    factory = lambda _kind: Store()
    assert not production_cases.final_dossier_indictment_ready(source, factory)
    branch.indictment_ready = True
    assert production_cases.final_dossier_indictment_ready(source, factory)
    branch.status = production_cases.STATUS_ACTIVE
    assert not production_cases.final_dossier_indictment_ready(source, factory)


def test_runtime_routes_require_russian_state_spelling_and_new_dossier_contract():
    from pathlib import Path

    instructions = Path(__file__).parents[1] / "data" / "instructions"
    for name in ("gov_common.txt", "ib_common.txt", "iad_common.txt",
                 "ogp_appeal.txt"):
        text = (instructions / name).read_text(encoding="utf-8")
        assert "Название штата всегда пиши только по-русски: «Сан-Андреас»." in text
        assert "англоязычное написание названия штата" in text
    for name in ("gov_common.txt", "ib_common.txt"):
        text = (instructions / name).read_text(encoding="utf-8")
        assert "Раздел V" in text and "обвинительное заключение" in text
        assert "не создавай протокол" in text
