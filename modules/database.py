import os
import sqlite3
import math
import json
import hashlib
import secrets
import hmac

from datetime import datetime
from contextlib import contextmanager


# =====================================================
# 1. DATABASE CONFIGURATION
# =====================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

DATABASE_FOLDER = os.path.join(
    BASE_DIR,
    "database"
)

os.makedirs(DATABASE_FOLDER, exist_ok=True)

DATABASE_PATH = os.environ.get(
    "VIVAVOICE_DB_PATH",
    os.path.join(DATABASE_FOLDER, "vivavoice.db")
)

os.makedirs(
    os.path.dirname(os.path.abspath(DATABASE_PATH)),
    exist_ok=True
)


# =====================================================
# 2. DATABASE CONNECTION
# =====================================================

def get_connection():

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")

    return connection


@contextmanager
def database_session():

    connection = get_connection()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# =====================================================
# 3. DATABASE INITIALIZATION AND MIGRATION
# =====================================================

def initialize_database():

    with database_session() as connection:

        # STUDENTS TABLE

        connection.execute("""
            CREATE TABLE IF NOT EXISTS students (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                student_id TEXT NOT NULL UNIQUE COLLATE NOCASE,

                full_name TEXT NOT NULL,

                password_hash TEXT NOT NULL,

                created_at TEXT NOT NULL,

                is_active INTEGER NOT NULL DEFAULT 1

            )
        """)

        # ATTEMPTS TABLE

        connection.execute("""
            CREATE TABLE IF NOT EXISTS attempts (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                student_id TEXT,

                topic TEXT NOT NULL,

                question TEXT NOT NULL,

                answer_text TEXT,

                reference_answer TEXT,

                difficulty TEXT,

                score REAL NOT NULL
                    CHECK(score >= 0 AND score <= 10),

                covered_points TEXT,

                missed_points TEXT,

                session_id TEXT,

                date TEXT NOT NULL,

                FOREIGN KEY(student_id)
                    REFERENCES students(student_id)

            )
        """)

        # MIGRATE EXISTING ATTEMPTS TABLE

        existing_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(attempts)"
            ).fetchall()
        }

        new_columns = {

            "student_id": "TEXT",

            "answer_text": "TEXT",

            "reference_answer": "TEXT",

            "difficulty": "TEXT",

            "covered_points": "TEXT",

            "missed_points": "TEXT",

            "session_id": "TEXT"

        }

        for column, data_type in new_columns.items():

            if column not in existing_columns:

                connection.execute(
                    f"""
                    ALTER TABLE attempts
                    ADD COLUMN {column} {data_type}
                    """
                )

        # INDEXES

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_attempts_topic
            ON attempts(topic)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_attempts_date
            ON attempts(date)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_attempts_student
            ON attempts(student_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_attempts_student_date
            ON attempts(student_id, date)
        """)


# =====================================================
# 4. VALIDATION FUNCTIONS
# =====================================================

def validate_text(value, field_name):

    if value is None:
        raise ValueError(f"{field_name} cannot be empty.")

    value = str(value).strip()

    if not value:
        raise ValueError(f"{field_name} cannot be empty.")

    return value


def normalize_student_id(student_id):

    student_id = validate_text(
        student_id,
        "Student ID"
    )

    if len(student_id) > 50:
        raise ValueError("Student ID is too long.")

    return student_id.upper()


def validate_score(score):

    try:
        score = float(score)

    except (ValueError, TypeError):
        raise ValueError("Score must be a valid number.")

    if not math.isfinite(score):
        raise ValueError("Score must be finite.")

    if not 0 <= score <= 10:
        raise ValueError("Score must be between 0 and 10.")

    return round(score, 2)


def serialize_points(points):

    if points is None:
        return json.dumps([])

    if isinstance(points, str):
        return json.dumps([points])

    return json.dumps(list(points), ensure_ascii=False)


def deserialize_points(value):

    if not value:
        return []

    try:
        result = json.loads(value)

        return result if isinstance(result, list) else []

    except (ValueError, TypeError):
        return []


# =====================================================
# 5. PASSWORD SECURITY
# =====================================================

PASSWORD_ITERATIONS = 310000


def hash_password(password):

    if not isinstance(password, str):
        raise ValueError("Password must be text.")

    if len(password) < 8:
        raise ValueError(
            "Password must contain at least 8 characters."
        )

    if len(password) > 128:
        raise ValueError("Password is too long.")

    salt = secrets.token_bytes(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS
    )

    return (
        f"pbkdf2_sha256${PASSWORD_ITERATIONS}"
        f"${salt.hex()}${password_hash.hex()}"
    )


def verify_password(password, stored_hash):

    try:
        algorithm, iterations, salt, expected_hash = (
            stored_hash.split("$")
        )

        if algorithm != "pbkdf2_sha256":
            return False

        actual_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt),
            int(iterations)
        )

        return hmac.compare_digest(
            actual_hash.hex(),
            expected_hash
        )

    except (ValueError, TypeError, AttributeError):
        return False


# =====================================================
# 6. STUDENT REGISTRATION
# =====================================================

def register_student(student_id, full_name, password):

    student_id = normalize_student_id(student_id)

    full_name = validate_text(
        full_name,
        "Full name"
    )

    if len(full_name) > 100:
        raise ValueError("Name is too long.")

    password_hash = hash_password(password)

    current_time = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    with database_session() as connection:

        existing = connection.execute(
            """
            SELECT id
            FROM students
            WHERE student_id = ?
            """,
            (student_id,)
        ).fetchone()

        if existing:
            raise ValueError(
                "This Student ID is already registered."
            )

        cursor = connection.execute(
            """
            INSERT INTO students
            (
                student_id,
                full_name,
                password_hash,
                created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                student_id,
                full_name,
                password_hash,
                current_time
            )
        )

        return cursor.lastrowid


# =====================================================
# 7. STUDENT LOGIN AUTHENTICATION
# =====================================================

def authenticate_student(student_id, password):

    student_id = normalize_student_id(student_id)

    if not isinstance(password, str):
        return None

    with database_session() as connection:

        student = connection.execute(
            """
            SELECT *
            FROM students
            WHERE student_id = ?
            AND is_active = 1
            """,
            (student_id,)
        ).fetchone()

    if student is None:
        return None

    if not verify_password(
        password,
        student["password_hash"]
    ):
        return None

    # Never return the password hash.

    return {
        "id": student["id"],
        "student_id": student["student_id"],
        "full_name": student["full_name"],
        "created_at": student["created_at"]
    }


# =====================================================
# 8. GET STUDENT INFORMATION
# =====================================================

def get_student_by_id(student_id):

    student_id = normalize_student_id(student_id)

    with database_session() as connection:

        student = connection.execute(
            """
            SELECT
                id,
                student_id,
                full_name,
                created_at,
                is_active
            FROM students
            WHERE student_id = ?
            """,
            (student_id,)
        ).fetchone()

    if student is None:
        return None

    return dict(student)


def get_all_students():

    with database_session() as connection:

        rows = connection.execute(
            """
            SELECT
                student_id,
                full_name,
                created_at,
                is_active
            FROM students
            ORDER BY full_name
            """
        ).fetchall()

    return [dict(row) for row in rows]


def get_total_students():

    with database_session() as connection:

        result = connection.execute(
            "SELECT COUNT(*) AS total FROM students"
        ).fetchone()

    return int(result["total"])


# =====================================================
# 9. SAVE STUDENT ATTEMPT
# =====================================================

def save_attempt(
    topic,
    question,
    score,
    student_id=None,
    answer_text="",
    reference_answer="",
    difficulty="",
    covered_points=None,
    missed_points=None,
    session_id=None
):

    topic = validate_text(topic, "Topic")

    question = validate_text(question, "Question")

    score = validate_score(score)

    current_date = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    if student_id is not None:

        student_id = normalize_student_id(student_id)

        if get_student_by_id(student_id) is None:
            raise ValueError("Student does not exist.")

    with database_session() as connection:

        cursor = connection.execute(
            """
            INSERT INTO attempts
            (
                student_id,
                topic,
                question,
                answer_text,
                reference_answer,
                difficulty,
                score,
                covered_points,
                missed_points,
                session_id,
                date
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_id,
                topic,
                question,
                answer_text,
                reference_answer,
                difficulty,
                score,
                serialize_points(covered_points),
                serialize_points(missed_points),
                session_id,
                current_date
            )
        )

        return cursor.lastrowid


# =====================================================
# 10. CONVERT DATABASE ROWS
# =====================================================

def convert_rows(rows):

    results = []

    for row in rows:

        item = dict(row)

        item["score"] = float(item["score"])

        item["covered_points"] = deserialize_points(
            item.get("covered_points")
        )

        item["missed_points"] = deserialize_points(
            item.get("missed_points")
        )

        results.append(item)

    return results


# =====================================================
# 11. COMMON STUDENT FILTER
# =====================================================

def student_filter(student_id):

    if student_id is None:
        return "", ()

    return " WHERE student_id = ?", (
        normalize_student_id(student_id),
    )


# =====================================================
# 12. GET ALL ATTEMPTS
# =====================================================

def get_all_attempts(student_id=None):

    where, params = student_filter(student_id)

    with database_session() as connection:

        rows = connection.execute(
            f"""
            SELECT *
            FROM attempts
            {where}
            ORDER BY id DESC
            """,
            params
        ).fetchall()

    return convert_rows(rows)


# =====================================================
# 13. GET TOTAL ATTEMPTS
# =====================================================

def get_total_attempts(student_id=None):

    where, params = student_filter(student_id)

    with database_session() as connection:

        result = connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM attempts
            {where}
            """,
            params
        ).fetchone()

    return int(result["total"])


# =====================================================
# 14. GET RECENT ATTEMPTS
# =====================================================

def get_recent_attempts(limit=5, student_id=None):

    try:
        limit = int(limit)

    except (ValueError, TypeError):
        limit = 5

    limit = max(1, min(limit, 1000))

    where, params = student_filter(student_id)

    with database_session() as connection:

        rows = connection.execute(
            f"""
            SELECT *
            FROM attempts
            {where}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit)
        ).fetchall()

    return convert_rows(rows)


# =====================================================
# 15. GET TOPIC-WISE ATTEMPTS
# =====================================================

def get_topic_attempts(topic, student_id=None):

    if topic is None or not str(topic).strip():
        return []

    topic = str(topic).strip()

    where, params = student_filter(student_id)

    if where:
        where += " AND LOWER(TRIM(topic)) = LOWER(TRIM(?))"
    else:
        where = " WHERE LOWER(TRIM(topic)) = LOWER(TRIM(?))"

    with database_session() as connection:

        rows = connection.execute(
            f"""
            SELECT *
            FROM attempts
            {where}
            ORDER BY id DESC
            """,
            (*params, topic)
        ).fetchall()

    return convert_rows(rows)


# =====================================================
# 16. GET HIGHEST SCORE
# =====================================================

def get_highest_score(student_id=None):

    where, params = student_filter(student_id)

    with database_session() as connection:

        result = connection.execute(
            f"""
            SELECT MAX(score) AS highest
            FROM attempts
            {where}
            """,
            params
        ).fetchone()

    return round(float(result["highest"] or 0), 1)


# =====================================================
# 17. GET AVERAGE SCORE
# =====================================================

def get_average_score(student_id=None):

    where, params = student_filter(student_id)

    with database_session() as connection:

        result = connection.execute(
            f"""
            SELECT AVG(score) AS average
            FROM attempts
            {where}
            """,
            params
        ).fetchone()

    return round(float(result["average"] or 0), 1)


# =====================================================
# 18. GET TOPIC-WISE PERFORMANCE
# =====================================================

def get_topic_performance(student_id=None):

    where, params = student_filter(student_id)

    if where:
        where += " GROUP BY LOWER(TRIM(topic))"
    else:
        where = " GROUP BY LOWER(TRIM(topic))"

    with database_session() as connection:

        rows = connection.execute(
            f"""
            SELECT
                topic,
                COUNT(*) AS total_attempts,
                ROUND(AVG(score), 1) AS average_score,
                MAX(score) AS highest_score,
                MIN(score) AS lowest_score
            FROM attempts
            {where}
            ORDER BY average_score DESC
            """,
            params
        ).fetchall()

    return [
        {
            "topic": row["topic"],
            "total_attempts": int(row["total_attempts"]),
            "average_score": float(row["average_score"] or 0),
            "highest_score": float(row["highest_score"] or 0),
            "lowest_score": float(row["lowest_score"] or 0)
        }
        for row in rows
    ]


# =====================================================
# 19. GET WEAK TOPICS
# =====================================================

def get_weak_topics(threshold=5.0, student_id=None):

    threshold = validate_score(threshold)

    where, params = student_filter(student_id)

    if where:
        where += " GROUP BY LOWER(TRIM(topic)) HAVING AVG(score) < ?"
    else:
        where = " GROUP BY LOWER(TRIM(topic)) HAVING AVG(score) < ?"

    with database_session() as connection:

        rows = connection.execute(
            f"""
            SELECT
                topic,
                COUNT(*) AS total_attempts,
                ROUND(AVG(score), 1) AS average_score
            FROM attempts
            {where}
            ORDER BY average_score ASC
            """,
            (*params, threshold)
        ).fetchall()

    return [
        {
            "topic": row["topic"],
            "total_attempts": int(row["total_attempts"]),
            "average_score": float(row["average_score"] or 0)
        }
        for row in rows
    ]


# =====================================================
# 20. GET OVERALL STATISTICS
# =====================================================

def get_overall_statistics(student_id=None):

    where, params = student_filter(student_id)

    with database_session() as connection:

        result = connection.execute(
            f"""
            SELECT
                COUNT(*) AS total_attempts,
                COUNT(DISTINCT LOWER(TRIM(topic))) AS total_topics,
                AVG(score) AS average_score,
                MAX(score) AS highest_score,
                MIN(score) AS lowest_score
            FROM attempts
            {where}
            """,
            params
        ).fetchone()

    return {

        "total_attempts": int(
            result["total_attempts"] or 0
        ),

        "total_topics": int(
            result["total_topics"] or 0
        ),

        "average_score": round(
            float(result["average_score"] or 0), 1
        ),

        "highest_score": round(
            float(result["highest_score"] or 0), 1
        ),

        "lowest_score": round(
            float(result["lowest_score"] or 0), 0
        )
    }


# =====================================================
# 21. INITIALIZE DATABASE AUTOMATICALLY
# =====================================================

initialize_database()