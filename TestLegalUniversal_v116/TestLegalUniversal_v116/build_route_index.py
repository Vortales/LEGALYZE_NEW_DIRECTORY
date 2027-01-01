"""Build the three-level, code-free route index for this release."""
from __future__ import annotations

import ast
import json
from datetime import date
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
JSON_PATH = ROOT / "route_index.json"
MARKDOWN_PATH = ROOT / "route_index.md"

FILE_PURPOSE = {
    "main.py": "Главное приложение: окна, аудио workflow, интеграция чата и запуск.",
    "audio_attachment.py": "Распознавание расширений и точное состояние вложения в composer без посторонних сигналов.",
    "audio_recorder.py": "Захват, смешивание, нормализация и сохранение MP3.",
    "gui_state_audit.py": "Аудит реальных изменений видимого состояния GUI без записи текста.",
    "hotkey_policy.py": "Правила горячих клавиш во время операций раздела «Документ».",
    "config.py": "Версии, сроки пробного доступа, параметры и пути приложения.",
    "png_output.py": "Режимы PNG, очистка устаревшего вывода и сохранение длинного непрерывного холста.",
    "gov_instructions.py": "Выбор runtime-инструкций только для режимов Government.",
    "ib_instructions.py": "Выбор runtime-инструкций IB вместе с общими статусами и источниками фактов.",
    "evidence_statuses.txt": "Единые runtime-правила статусов существенных фактов и конкретных источников для Government/IB.",
    "instruction_resources.py": "Общий поиск файлов инструкций без выбора ведомственных правил.",
    "production_cases.py": "Независимые уголовные/административные ветви и проверенная сводка для последнего DJA-шага.",
    "production_workflow.py": "Цепочка отдельного производства, уточнения и структурированный документ конкретной уголовной или административной ветви.",
    "production_ui.py": "Интерфейс работы с отдельной уголовной или административной ветвью.",
    "production_start_ui.py": "Форма начала отдельной уголовной или административной ветви из завершённого шага.",
    "documents_menu.py": "Каталог экранов документов и настроек PNG.",
    "instructions.py": "Совместимый фасад маршрутов, разделов IAD/ID и отдельного обращения в ОГП.",
    "diagnostics.py": "Безопасное структурированное журналирование и диагностическая обвязка.",
    "response_audit.py": "Локальные снимки AI-ответов и статусы жизненного цикла, сформированные событиями приложения.",
    "gov_as_decision.py": "Строгое применение решения об ордере AS с безопасной обработкой повторной доставки.",
    "browser_trace.py": "Файловая диагностика геометрии, сетевых событий и структурных изменений DOM.",
}

FRAGMENT_PURPOSE = {
    "browser_trace.py": {
        "record_cdp_event": "Allowlist-сбор Network-метаданных без URL, заголовков и тел.",
        "record_dom_snapshot": "Фиксация только агрегированной структуры DOM без текстов и значений.",
        "audit_export": "Безопасный аудит вложений: статусы/счётчики/размеры без имён файлов.",
    },
    "main.py": {
        "CDP.send": "Доставка событий CDP и безопасная передача сетевых метаданных в файловый аудит.",
        "_BrowserAuditPoller.run": "Неблокирующий периодический опрос агрегированных DOM-изменений.",
        "MainWindow._set_status": "Переход главной строки статуса с безопасной записью fingerprint и цвета.",
        "wait_for_chat_surface": "Пропускает только распознанную поверхность целевого AI-чата; login/unknown/other не получают статус готовности.",
        "MainWindow._on_audio_upload_complete": "Завершение аудио upload: снять busy, показать итог и записать код результата.",
        "MainWindow._watch_document_answer": "Начинает app-side lifecycle-наблюдение за ответом без записи текста запроса.",
        "MainWindow._apply_document_answer": "Сохраняет выбранный ответ локально и маршрутизирует его в обработчик шага.",
        "MainWindow._pending_answer_received": "Отмечает принятый ответ и освобождает соответствующую заявку.",
        "MainWindow._report_answer_not_recognized": "Фиксирует непрошедший разбор как нераспознанный ответ.",
        "MainWindow._apply_gov_as_decision": "Применяет сохранённое решение AS, завершает ожидание и безопасно обрабатывает повторы.",
        "AudioUploadThread._observe_state": "Изменение фактического сигнала composer: наличие/загрузка/error/Send.",
        "AudioUploadThread._wait_for_base_upload": "Ожидание базовых вложений и фиксация переходов состояния потока.",
    },
    "audio_attachment.py": {
        "exact_filename_count": "Точное количество matching chips с fallback на ready-only имена composer.",
        "audio_attachment_status": "Состояние точного target chip; чужие spinner/error не приписываются этому файлу.",
        "scope_js_attachment_extension_pattern": "Локальная привязка regex для повторного Runtime.evaluate без global const redeclaration.",
        "is_supported_attachment_filename": "Проверка имени по расширениям, включая mp3.",
    },
    "gui_state_audit.py": {
        "GuiStateAudit._capture": "Сравнение снимка с предыдущим; одинаковые повторные состояния не журналируются.",
    },
}


def _display_name(name: str) -> str:
    return name.replace("_", " ").strip()


def _doc(node: ast.AST) -> str:
    text = ast.get_docstring(node, clean=True) or ""
    text = re.sub(r"\s+", " ", text).strip()
    if text:
        return text.split(". ", 1)[0].rstrip(".") + ("." if "." in text else "")
    name = getattr(node, "name", "участок кода")
    return f"Обработчик «{_display_name(name)}» в составе приложения."


def _callables(tree: ast.AST) -> list[dict]:
    result = []

    def visit(body, prefix=""):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qname = f"{prefix}.{node.name}" if prefix else node.name
                result.append({
                    "level": 2,
                    "name": qname,
                    "kind": "async function" if isinstance(node, ast.AsyncFunctionDef) else "function/method",
                    "lines": [node.lineno, getattr(node, "end_lineno", node.lineno)],
                    "description": _doc(node),
                })
                # Include nested local callables at the same level, qualified by owner.
                visit(node.body, qname)
            elif isinstance(node, ast.ClassDef):
                visit(node.body, f"{prefix}.{node.name}" if prefix else node.name)
    visit(tree.body)
    return sorted(result, key=lambda item: (item["lines"][0], item["name"]))


def _module_fragments(tree: ast.AST) -> list[dict]:
    fragments = []
    nodes = [node for node in tree.body if not isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    groups = []
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            category = ("imports", "Импорты", "Подключение библиотек и внутренних модулей.")
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            category = ("configuration", "Константы и настройки", "Значения уровня модуля и таблицы конфигурации.")
        elif isinstance(node, ast.If) and "__name__" in ast.unparse(node.test):
            category = ("entrypoint", "Точка входа", "Запуск приложения при непосредственном вызове файла.")
        else:
            category = ("module_logic", "Прочая логика модуля", "Инициализация и другие фрагменты вне функций/методов.")
        if groups and groups[-1][0] == category[0] and node.lineno <= groups[-1][2] + 1:
            groups[-1][2] = getattr(node, "end_lineno", node.lineno)
        else:
            groups.append([category[0], category[1], getattr(node, "end_lineno", node.lineno),
                           node.lineno, category[2]])
    for index, (kind, title, end, start, description) in enumerate(groups, 1):
        fragments.append({
            "level": 3,
            "name": f"{title} #{index}",
            "kind": kind,
            "lines": [start, end],
            "description": description,
        })
    return fragments


def _selected_fragments(path: str, tree: ast.AST) -> list[dict]:
    fragments = []
    wanted = FRAGMENT_PURPOSE.get(path, {})
    if not wanted:
        return []
    found = {}

    def visit(node, prefix=""):
        for child in getattr(node, "body", []):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}.{child.name}" if prefix else child.name)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qname = f"{prefix}.{child.name}" if prefix else child.name
                visit(child, qname)
            elif isinstance(child, ast.Call):
                key = prefix
                if key in wanted and isinstance(child.func, ast.Attribute) and child.func.attr == "event":
                    found.setdefault(key, child)
                visit(child, prefix)
            else:
                visit(child, prefix)
    visit(tree)

    # For a behavioral correction, index the whole named helper when its key
    # branch is not represented by a standalone call expression.
    for key, purpose in wanted.items():
        owner = key.rsplit(".", 1)[-1]
        matching = [node for node in ast.walk(tree)
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    and node.name == owner]
        node = found.get(key) or (matching[0] if matching else None)
        if node is not None:
            fragments.append({
                "level": 3,
                "name": key,
                "kind": "behavioral section",
                "lines": [node.lineno, getattr(node, "end_lineno", node.lineno)],
                "description": purpose,
            })
    return fragments


def _release_name() -> str:
    """Derive the displayed release from this versioned source directory."""
    prefix = "TestLegalUniversal_"
    if not ROOT.name.startswith(prefix):
        raise ValueError(f"Unexpected version directory name: {ROOT.name}")
    return f"TestLegalUniversal {ROOT.name[len(prefix):]}"


def _release_date() -> date:
    """Use the version's declared preparation/release date when available."""
    try:
        text = (ROOT / "config.py").read_text(encoding="utf-8-sig")
        match = re.search(r'^\s*RELEASE_DATE\s*=\s*["\'](\d{4}-\d{2}-\d{2})["\']', text, re.M)
        if match:
            return date.fromisoformat(match.group(1))
    except Exception:
        pass
    return date.today()


def build() -> tuple[dict, str]:
    release_name = _release_name()
    files = []
    skip_parts = {".git", "__pycache__", ".pytest_cache", "build", "dist", ".venv"}
    for source in sorted(ROOT.rglob("*.py")):
        if any(part in skip_parts for part in source.parts):
            continue
        relative = source.relative_to(ROOT).as_posix()
        text = source.read_text(encoding="utf-8-sig")
        tree = ast.parse(text, filename=relative)
        callables = _callables(tree)
        fragments = _module_fragments(tree) + _selected_fragments(relative, tree)
        files.append({
            "level": 1,
            "name": source.name,
            "path": relative,
            "lines": [1, len(text.splitlines())],
            "description": FILE_PURPOSE.get(source.name, _doc(tree)),
            "level_2_callables": callables,
            "level_3_fragments": sorted(fragments, key=lambda item: (item["lines"][0], item["name"])),
        })

    index = {
        "schema": "legalyze.route-index.v1",
        "release": release_name,
        "generated_on": _release_date().isoformat(),
        "content_policy": "Paths, line ranges, names and descriptions only; no source excerpts.",
        "levels": [
            {"level": 1, "name": "Python files", "items": files},
            {"level": 2, "name": "Functions and methods", "source": "level_2_callables per file"},
            {"level": 3, "name": "Other code fragments", "source": "level_3_fragments per file"},
        ],
    }
    lines = [
        f"# Route index — {release_name}",
        "",
        f"Generated: {index['generated_on']}",
        "",
        "Three levels: **1 — Python files**, **2 — functions/methods**, **3 — other code fragments**.",
        "This index contains paths, line ranges, names and descriptions; it does not copy source code.",
        "",
    ]
    for item in files:
        lines += [f"## Level 1 · `{item['path']}` · lines {item['lines'][0]}–{item['lines'][1]}",
                  "", item["description"], "", "### Level 2 · Functions and methods", ""]
        if item["level_2_callables"]:
            lines += ["| Name | Lines | Purpose |", "|---|---:|---|"]
            for call in item["level_2_callables"]:
                lines.append(f"| `{call['name']}` | {call['lines'][0]}–{call['lines'][1]} | {call['description']} |")
        else:
            lines.append("No functions or methods.")
        lines += ["", "### Level 3 · Other fragments", ""]
        if item["level_3_fragments"]:
            lines += ["| Name | Lines | Purpose |", "|---|---:|---|"]
            for fragment in item["level_3_fragments"]:
                lines.append(f"| `{fragment['name']}` | {fragment['lines'][0]}–{fragment['lines'][1]} | {fragment['description']} |")
        else:
            lines.append("No separately catalogued fragments.")
        lines.append("")
    return index, "\n".join(lines).rstrip() + "\n"


def main() -> None:
    index, markdown = build()
    JSON_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    MARKDOWN_PATH.write_text(markdown, encoding="utf-8")
    print(f"Wrote {JSON_PATH.name} and {MARKDOWN_PATH.name} for {len(index['levels'][0]['items'])} Python files")


if __name__ == "__main__":
    main()
