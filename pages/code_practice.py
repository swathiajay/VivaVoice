import ast
import os
import sqlite3
import subprocess
import sys
import tempfile
import time

import streamlit as st

st.set_page_config(
    page_title="VivaVoice - Code Practice",
    page_icon="💻",
    layout="wide",
)

st.title("💻 Code Practice")

UNSAFE_CODE_EXECUTION_ENABLED = (
    os.getenv("VIVAVOICE_ENABLE_UNSAFE_CODE_EXECUTION", "").strip().lower()
    in {"1", "true", "yes"}
)
MAX_CODE_CHARS = 20_000
SQL_TIMEOUT_SECONDS = 2
SQL_MAX_ROWS = 1_000
SQL_MAX_OUTPUT_CHARS = 100_000

DEFAULT_CODES = {
    "Python": '''a = int(input("Enter the first number: "))
b = int(input("Enter the second number: "))

total = a + b

print("Sum of two numbers is", total)
''',
    "Java": '''import java.util.Scanner;

public class Main {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);

        System.out.print("Enter the first number: ");
        int a = sc.nextInt();

        System.out.print("Enter the second number: ");
        int b = sc.nextInt();

        int total = a + b;

        System.out.println("Sum of two numbers is " + total);
        sc.close();
    }
}
''',
    "SQL": "SELECT 10 + 20 AS total;\n",
}

SESSION_DEFAULTS = {
    "input_step": 0,
    "input_values": [],
    "input_prompts": [],
    "execution_result": None,
    "execution_error": None,
    "active_language": None,
}

for key, value in SESSION_DEFAULTS.items():
    st.session_state.setdefault(key, value)


def reset_execution():
    st.session_state.input_step = 0
    st.session_state.input_values = []
    st.session_state.input_prompts = []
    st.session_state.execution_result = None
    st.session_state.execution_error = None


def get_python_inputs(source_code: str) -> list[str]:
    tree = ast.parse(source_code)
    calls = []

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "input"
        ):
            prompt = "Enter your value"
            if node.args:
                try:
                    prompt = str(ast.literal_eval(node.args[0]))
                except Exception:
                    pass
            calls.append((node.lineno, node.col_offset, prompt.strip()))

    calls.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in calls]


def get_java_input_specs(source_code: str) -> list[tuple[str, str]]:
    """Return (display_prompt, raw_print_text) pairs for Scanner reads."""
    import re

    reads = list(
        re.finditer(
            r"\.next(?:Int|Line|Double|Float|Long|Short|Byte)?\s*\(",
            source_code,
        )
    )
    print_pattern = re.compile(
        r'System\.out\.(print(?:ln)?)\s*\(\s*"((?:\\.|[^"\\])*)"\s*\)\s*;'
    )
    prints = list(print_pattern.finditer(source_code))

    used = set()
    specs = []

    for idx, read in enumerate(reads):
        candidates = [
            (i, p)
            for i, p in enumerate(prints)
            if p.end() <= read.start() and i not in used
        ]
        if candidates:
            p_idx, p_match = candidates[-1]
            used.add(p_idx)
            method = p_match.group(1)
            raw_literal = p_match.group(2)
            try:
                unescaped = bytes(raw_literal, "utf-8").decode("unicode_escape")
            except Exception:
                unescaped = raw_literal
            raw_emitted = unescaped + ("\n" if method == "println" else "")
            display_prompt = unescaped.strip() or f"Enter input {idx + 1}"
            specs.append((display_prompt, raw_emitted))
        else:
            fallback = f"Enter input {idx + 1}"
            specs.append((fallback, ""))

    return specs


def execute_python(source_code: str, values: list[str]) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = f"{temp_dir}/main.py"
        wrapper = f"""
import builtins

_values = iter({values!r})

def _quiet_input(prompt=""):
    try:
        return next(_values)
    except StopIteration:
        raise EOFError("Not enough input values provided.")

builtins.input = _quiet_input
exec(compile({source_code!r}, "main.py", "exec"), {{"__name__": "__main__"}})
"""
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(wrapper)

        proc = subprocess.run(
            [sys.executable, file_path],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0:
            return False, proc.stderr.strip() or "Python execution failed."
        return True, proc.stdout


def execute_java(
    source_code: str, values: list[str], raw_prompts: list[str]
) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = f"{temp_dir}/Main.java"
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(source_code)

        compile_proc = subprocess.run(
            ["javac", file_path],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if compile_proc.returncode != 0:
            return False, compile_proc.stderr.strip() or "Compilation failed."

        stdin_payload = "\n".join(values) + ("\n" if values else "")
        run_proc = subprocess.run(
            ["java", "-cp", temp_dir, "Main"],
            input=stdin_payload,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if run_proc.returncode != 0:
            return False, run_proc.stderr.strip() or "Runtime error occurred."

        output = run_proc.stdout
        for raw_prompt in raw_prompts:
            if raw_prompt:
                output = output.replace(raw_prompt, "", 1)

        return True, output


def split_sql_statements(source_code: str) -> list[str]:
    statements = []
    current = []

    for ch in source_code:
        current.append(ch)
        if ch == ";":
            candidate = "".join(current)
            if sqlite3.complete_statement(candidate):
                if candidate.strip():
                    statements.append(candidate.strip())
                current = []

    remainder = "".join(current).strip()
    if remainder:
        statements.append(remainder)

    return statements


def execute_sql(source_code: str) -> tuple[bool, str]:
    conn = sqlite3.connect(":memory:")
    conn.enable_load_extension(False)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, SQL_MAX_OUTPUT_CHARS)
    conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, MAX_CODE_CHARS)
    conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 100)

    def authorize(*args):
        action, arg1, arg2 = args[:3]
        if action in {
            sqlite3.SQLITE_ATTACH,
            sqlite3.SQLITE_DETACH,
            sqlite3.SQLITE_PRAGMA,
        }:
            return sqlite3.SQLITE_DENY
        if (
            action == sqlite3.SQLITE_FUNCTION
            and str(arg2 or arg1 or "").lower() == "load_extension"
        ):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    conn.set_authorizer(authorize)
    deadline = time.monotonic() + SQL_TIMEOUT_SECONDS
    conn.set_progress_handler(
        lambda: int(time.monotonic() >= deadline),
        1_000,
    )
    try:
        lines = []
        output_size = 0
        for stmt in split_sql_statements(source_code):
            cursor = conn.execute(stmt)
            if cursor.description:
                cols = [col[0] for col in cursor.description]
                row_count = 0
                while True:
                    row = cursor.fetchone()
                    if row is None:
                        break
                    row_count += 1
                    if row_count > SQL_MAX_ROWS:
                        lines.append(
                            f"[Output truncated after {SQL_MAX_ROWS} rows.]"
                        )
                        return True, "\n".join(lines)

                    line = " | ".join(
                        f"{c}: {v}" for c, v in zip(cols, row)
                    )
                    remaining = SQL_MAX_OUTPUT_CHARS - output_size
                    if remaining <= 0:
                        lines.append("[Output truncated.]")
                        return True, "\n".join(lines)
                    if len(line) > remaining:
                        lines.append(line[:remaining])
                        lines.append("[Output truncated.]")
                        return True, "\n".join(lines)
                    lines.append(line)
                    output_size += len(line) + 1

        return True, ("\n".join(lines) if lines else "Query executed successfully.")
    except sqlite3.Error as err:
        if "interrupted" in str(err).lower():
            return False, (
                f"Query execution exceeded the "
                f"{SQL_TIMEOUT_SECONDS}-second time limit."
            )
        return False, str(err)
    finally:
        conn.close()


def run_program(
    lang: str, source_code: str, values: list[str], raw_prompts: list[str]
) -> tuple[bool, str]:
    if len(source_code) > MAX_CODE_CHARS:
        return False, f"Code exceeds the {MAX_CODE_CHARS:,}-character limit."

    if lang in {"Python", "Java"} and not UNSAFE_CODE_EXECUTION_ENABLED:
        return False, (
            f"{lang} execution is disabled by default because it runs code "
            "on the application host. Use a private, trusted environment "
            "and explicitly enable VIVAVOICE_ENABLE_UNSAFE_CODE_EXECUTION "
            "only if you accept that risk."
        )

    try:
        if lang == "Python":
            return execute_python(source_code, values)
        if lang == "Java":
            return execute_java(source_code, values, raw_prompts)
        if lang == "SQL":
            return execute_sql(source_code)
        return False, f"Unsupported language: {lang}"
    except subprocess.TimeoutExpired:
        return False, "Execution timed out (limit: 10s)."
    except FileNotFoundError as err:
        return False, f"Compiler or runtime not found: {err}"
    except Exception as err:
        return False, str(err)


# --- UI ---

if not UNSAFE_CODE_EXECUTION_ENABLED:
    st.warning(
        "Python and Java execution are disabled by default to protect the "
        "application host. SQL runs in an in-memory database with time and "
        "output limits."
    )
else:
    st.error(
        "Unsafe local execution is enabled. Do not expose this instance "
        "to untrusted users or the public internet."
    )

language = st.selectbox("Select Programming Language", ["Python", "Java", "SQL"])

st.subheader(f"📝 {language} Code Editor")
code = st.text_area(
    "Write your program here",
    value=DEFAULT_CODES[language],
    height=320,
    key=f"editor_{language}",
)

if st.button(
    "▶ Run Code",
    use_container_width=True,
    disabled=(
        language in {"Python", "Java"}
        and not UNSAFE_CODE_EXECUTION_ENABLED
    ),
):
    reset_execution()
    st.session_state.active_language = language

    try:
        if language == "Python":
            display_prompts = get_python_inputs(code)
            raw_prompts = []
        elif language == "Java":
            specs = get_java_input_specs(code)
            display_prompts = [s[0] for s in specs]
            raw_prompts = [s[1] for s in specs]
        else:
            display_prompts = []
            raw_prompts = []

        st.session_state.input_prompts = display_prompts
        st.session_state.raw_prompts = raw_prompts

        if not display_prompts:
            ok, out = run_program(language, code, [], [])
            if ok:
                st.session_state.execution_result = out
            else:
                st.session_state.execution_error = out
    except SyntaxError as err:
        st.session_state.execution_error = f"SyntaxError: {err}"
    except Exception as err:
        st.session_state.execution_error = str(err)

active_lang = st.session_state.active_language or language
prompts = st.session_state.input_prompts
step = st.session_state.input_step

if (
    prompts
    and st.session_state.execution_result is None
    and st.session_state.execution_error is None
    and step < len(prompts)
):
    st.divider()
    st.markdown(f"### {prompts[step]} ({step + 1}/{len(prompts)})")

    with st.form(key=f"input_form_{active_lang}_{step}"):
        user_value = st.text_input("Enter your value", key=f"user_input_{active_lang}_{step}")
        submitted = st.form_submit_button("Enter ➜", use_container_width=True)

        if submitted:
            if not user_value.strip():
                st.error("Please enter a valid value.")
            else:
                st.session_state.input_values.append(user_value.rstrip("\r\n"))
                st.session_state.input_step += 1

                if st.session_state.input_step == len(prompts):
                    ok, out = run_program(
                        active_lang,
                        code,
                        st.session_state.input_values,
                        st.session_state.get("raw_prompts", []),
                    )
                    if ok:
                        st.session_state.execution_result = out
                    else:
                        st.session_state.execution_error = out

                st.rerun()

if st.session_state.execution_result is not None:
    st.divider()
    st.markdown("### ✅ Result")
    result_text = st.session_state.execution_result.strip()
    if result_text:
        st.success(result_text)
    if st.button("🔄 Run Again"):
        reset_execution()
        st.rerun()

if st.session_state.execution_error:
    st.divider()
    st.error(st.session_state.execution_error)
    if st.button("Try Again"):
        reset_execution()
        st.rerun()