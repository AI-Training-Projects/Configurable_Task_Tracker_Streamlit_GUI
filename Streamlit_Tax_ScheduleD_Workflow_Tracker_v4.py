
# Filename: Streamlit_Tax_ScheduleD_Workflow_Tracker_v4.py

import streamlit as st
import sqlite3
from datetime import datetime, date
import csv
import os

DB_FILE = "schedule_d_workflow_v4.db"

STATUS_OPTIONS = [
    "Not Started",
    "In Progress",
    "Ready for Review",
    "Finalized"
]

DEFAULT_TASKS = [
    (1, "Collect all 1099-B forms"),
    (2, "Download broker CSV transaction files"),
    (3, "Normalize and clean transaction data"),
    (4, "Compute holding periods and term classification"),
    (5, "Determine covered vs non-covered status"),
    (6, "Assign Form 8949 categories (A–F)"),
    (7, "Group transactions by category"),
    (8, "Summarize totals for each category"),
    (9, "Prepare Form 8949 pages"),
    (10, "Transfer totals to Schedule D"),
    (11, "Attach broker statements (if applicable)"),
    (12, "Finalize Schedule D workpapers"),
]

# ---------------------------------------------------------
# DATABASE INITIALIZATION
# ---------------------------------------------------------
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS tax_years (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year INTEGER NOT NULL UNIQUE
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year_id INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            task TEXT NOT NULL,
            status TEXT DEFAULT 'Not Started',
            completed INTEGER DEFAULT 0,
            completion_date TEXT,
            notes TEXT,
            FOREIGN KEY (year_id) REFERENCES tax_years(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            year_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            field TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            user_role TEXT NOT NULL,
            FOREIGN KEY (task_id) REFERENCES tasks(id)
        )
    """)

    conn.commit()
    conn.close()


def ensure_year_exists(year: int):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    c.execute("SELECT id FROM tax_years WHERE year = ?", (year,))
    row = c.fetchone()

    if row is None:
        c.execute("INSERT INTO tax_years (year) VALUES (?)", (year,))
        year_id = c.lastrowid

        tasks_to_insert = [
            (year_id, seq, task, "Not Started", 0, None, "")
            for seq, task in DEFAULT_TASKS
        ]
        c.executemany("""
            INSERT INTO tasks (year_id, seq, task, status, completed, completion_date, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, tasks_to_insert)

        conn.commit()

    conn.close()


# ---------------------------------------------------------
# DATA ACCESS LAYER
# ---------------------------------------------------------
def get_years():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, year FROM tax_years ORDER BY year DESC")
    rows = c.fetchall()
    conn.close()
    return rows


def get_year_id(year: int):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id FROM tax_years WHERE year = ?", (year,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else None


def get_tasks_for_year(year_id: int):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        SELECT id, seq, task, status, completed, completion_date, notes
        FROM tasks
        WHERE year_id = ?
        ORDER BY seq
    """, (year_id,))
    rows = c.fetchall()
    conn.close()
    return rows


def log_change(year_id, task_id, field, old_value, new_value, user_role):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        INSERT INTO audit_log (timestamp, year_id, task_id, field, old_value, new_value, user_role)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().isoformat(),
        year_id,
        task_id,
        field,
        old_value,
        new_value,
        user_role
    ))
    conn.commit()
    conn.close()


def update_task_field(task_id, year_id, field, old_value, new_value, user_role):
    if old_value == new_value:
        return

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(f"UPDATE tasks SET {field} = ? WHERE id = ?", (new_value, task_id))
    conn.commit()
    conn.close()

    log_change(year_id, task_id, field, old_value, new_value, user_role)


def reset_tasks_for_year(year_id: int):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM tasks WHERE year_id = ?", (year_id,))
    tasks_to_insert = [
        (year_id, seq, task, "Not Started", 0, None, "")
        for seq, task in DEFAULT_TASKS
    ]
    c.executemany("""
        INSERT INTO tasks (year_id, seq, task, status, completed, completion_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, tasks_to_insert)
    conn.commit()
    conn.close()


# ---------------------------------------------------------
# UI COMPONENTS
# ---------------------------------------------------------
def render_task_row(task, year_id, user_role):
    task_id, seq, task_text, status, completed, completion_date, notes = task

    st.write(f"### {seq}. {task_text}")

    col1, col2, col3 = st.columns([0.25, 0.25, 0.5])

    # Status dropdown with role-based restrictions
    with col1:
        allowed_statuses = STATUS_OPTIONS

        if user_role == "Preparer":
            allowed_statuses = ["Not Started", "In Progress", "Ready for Review"]
        elif user_role == "Reviewer":
            allowed_statuses = ["Ready for Review", "Finalized"]

        new_status = st.selectbox(
            "Status",
            options=allowed_statuses,
            index=allowed_statuses.index(status) if status in allowed_statuses else 0,
            key=f"status_{task_id}"
        )

    # Completion date
    with col2:
        new_date = st.date_input(
            "Completion Date",
            value=date.fromisoformat(completion_date) if completion_date else None,
            key=f"date_{task_id}"
        )

    # Notes
    with col3:
        new_notes = st.text_area(
            "Notes",
            value=notes or "",
            key=f"notes_{task_id}"
        )

    # Apply updates
    update_task_field(task_id, year_id, "status", status, new_status, user_role)
    update_task_field(task_id, year_id, "completion_date", completion_date, new_date.isoformat() if new_date else None, user_role)
    update_task_field(task_id, year_id, "notes", notes, new_notes, user_role)


# ---------------------------------------------------------
# MAIN APP
# ---------------------------------------------------------
def main():
    st.title("📊 Schedule D Workflow Tracker — MVP 4.0")
    st.write("Role-based workflow with audit logging and multi-year support.")

    init_db()

    # Role selection
    user_role = st.sidebar.radio("Select Role", ["Preparer", "Reviewer"])

    # Year selection
    st.sidebar.header("Tax Year Control")
    current_year = date.today().year
    ensure_year_exists(current_year)

    years = get_years()
    year_options = {str(y[1]): y[0] for y in years}
    selected_year_str = st.sidebar.selectbox(
        "Select Tax Year",
        options=list(year_options.keys()),
        index=0
    )
    selected_year_id = year_options[selected_year_str]
    selected_year = int(selected_year_str)

    st.subheader(f"Workflow Tasks — Tax Year {selected_year} ({user_role})")
    tasks = get_tasks_for_year(selected_year_id)

    for task in tasks:
        render_task_row(task, selected_year_id, user_role)

    st.markdown("---")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("🔄 Reset This Year"):
            reset_tasks_for_year(selected_year_id)
            st.warning(f"Workflow for {selected_year} reset.")
            st.experimental_rerun()

    with col2:
        if st.button("📤 Export Audit Log"):
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute("""
                SELECT timestamp, task_id, field, old_value, new_value, user_role
                FROM audit_log
                WHERE year_id = ?
                ORDER BY timestamp
            """, (selected_year_id,))
            rows = c.fetchall()
            conn.close()

            filename = f"audit_log_{selected_year}.csv"
            with open(filename, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["timestamp", "task_id", "field", "old_value", "new_value", "user_role"])
                writer.writerows(rows)

            st.success(f"Audit log exported to {filename}")
            with open(filename, "rb") as f:
                st.download_button("⬇️ Download Audit Log CSV", f, filename, "text/csv")


if __name__ == "__main__":
    main()