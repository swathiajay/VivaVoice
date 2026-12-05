from __future__ import annotations

import importlib.util
from io import BytesIO
from pathlib import Path

import pymupdf
from streamlit.testing.v1 import AppTest

import modules.answer_evaluator as answer_evaluator
import modules.llm_helper as llm_helper
from modules.pdf_processor import extract_text_from_pdf
from modules.question_generator import generate_viva_questions


def test_pdf_upload_extracts_text_from_an_in_memory_pdf():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (50, 80),
        "A variable stores a value assigned by a Python program.",
    )
    pdf_bytes = document.tobytes()
    document.close()

    extracted = extract_text_from_pdf(BytesIO(pdf_bytes))

    assert extracted is not None
    assert "variable stores a value" in extracted.lower()
    assert "Page 1" in extracted


def test_builtin_question_generation_works_without_ollama(monkeypatch):
    def unavailable(endpoint, **kwargs):
        raise ConnectionError(
            f"Ollama is unavailable for {endpoint} "
            f"(timeout={kwargs.get('timeout')})"
        )

    monkeypatch.setattr(llm_helper, "ollama_request", unavailable)

    assert llm_helper.list_models() == []

    questions = generate_viva_questions(
        context=(
            "Experiment 1: Variables\n"
            "Aim: To demonstrate how variables store data.\n"
            "Theory:\n"
            "A variable is a named memory location used to store a value. "
            "Python creates a variable when a value is assigned to it."
        ),
        topic="variables",
        number_of_questions=2,
    )

    assert questions
    assert all(item["question"] and item["reference"] for item in questions)


def test_answer_evaluator_uses_tfidf_when_sbert_is_unavailable(monkeypatch):
    monkeypatch.setattr(answer_evaluator, "is_sbert_available", lambda: False)

    result = answer_evaluator.evaluate_answer(
        "What is a variable in Python?",
        "A variable is a named memory location used to store a value.",
        "A variable is a named memory location used to store a value.",
    )

    assert result["evaluation_status"] == "completed"
    assert "TF-IDF fallback" in result["evaluation_method"]


def test_database_initialization_creates_tables_in_configured_path(
    monkeypatch,
    tmp_path,
):
    database_path = tmp_path / "test-vivavoice.db"
    monkeypatch.setenv("VIVAVOICE_DB_PATH", str(database_path))

    module_path = Path(__file__).parent / "modules" / "database.py"
    spec = importlib.util.spec_from_file_location(
        "vivavoice_database_readiness_test",
        module_path,
    )
    assert spec is not None and spec.loader is not None

    database = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(database)
    database.initialize_database()

    with database.get_connection() as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {"students", "attempts"}.issubset(tables)
    assert database_path.exists()


def test_code_practice_disables_host_execution_but_keeps_sql(
    monkeypatch,
    tmp_path,
):
    monkeypatch.delenv("VIVAVOICE_ENABLE_UNSAFE_CODE_EXECUTION", raising=False)
    page_path = Path(__file__).parent / "pages" / "code_practice.py"
    app = AppTest.from_file(str(page_path)).run(timeout=20)

    run_button = next(
        button for button in app.button if button.label == "▶ Run Code"
    )
    assert run_button.disabled
    assert not app.exception

    app.selectbox[0].set_value("SQL").run(timeout=20)
    run_button = next(
        button for button in app.button if button.label == "▶ Run Code"
    )
    run_button.click().run(timeout=20)

    assert any("total: 30" in message.value for message in app.success)

    external_database = tmp_path / "external.db"
    attach_statement = (
        "ATTACH DATABASE '"
        + str(external_database).replace("\\", "/")
        + "' AS external;"
    )
    app.text_area[0].set_value(attach_statement).run(timeout=20)
    run_button = next(
        button for button in app.button if button.label == "▶ Run Code"
    )
    run_button.click().run(timeout=20)

    assert any("not authorized" in message.value.lower() for message in app.error)
    assert not external_database.exists()

    app.text_area[0].set_value(
        "WITH RECURSIVE counter(n) AS ("
        "SELECT 1 UNION ALL SELECT n + 1 FROM counter"
        ") SELECT sum(n) FROM counter;"
    ).run(timeout=20)
    run_button = next(
        button for button in app.button if button.label == "▶ Run Code"
    )
    run_button.click().run(timeout=20)

    assert any("2-second time limit" in message.value for message in app.error)
