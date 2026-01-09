

import streamlit as st
import sqlite3
from datetime import date

DB_FILE = "schedule_d_workflow.db"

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
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY,
            task TEXT NOT NULL,
            completed INTEGER DEFAULT 0,
            completion_date TEXT
        )
    """)

    # Populate defaults if empty
    c.execute("SELECT COUNT(*) FROM tasks")
    if c.fetchone()[0] == 0:
        c.executemany(
            "INSERT INTO tasks (id, task, completed, completion_date) VALUES (?, ?, 0, NULL)",
            DEFAULT_TASKS
        )
        conn.commit()

    conn.close()


# ---------------------------------------------------------
# DATA ACCESS LAYER (DAO)
# ---------------------------------------------------------
def get_all_tasks():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, task, completed, completion_date FROM tasks ORDER BY id")
    rows = c.fetchall()
    conn.close()
    return rows


def update_task(task_id, completed, completion_date):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        UPDATE tasks
        SET completed = ?, completion_date = ?
        WHERE id = ?
    """, (completed, completion_date, task_id))
    conn.commit()
    conn.close()


def reset_tasks():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM tasks")
    c.executemany(
        "INSERT INTO tasks (id, task, completed, completion_date) VALUES (?, ?, 0, NULL)",
        DEFAULT_TASKS
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------
# UI COMPONENTS
# ---------------------------------------------------------
def render_task_row(task):
    task_id, task_text, completed, completion_date = task

    col1, col2, col3 = st.columns([0.1, 0.6, 0.3])

    with col1:
        new_completed = st.checkbox(
            "",
            value=bool(completed),
            key=f"chk_{task_id}"
        )

    with col2:
        st.write(f"**{task_id}. {task_text}**")

    with col3:
        new_date = st.date_input(
            "Completion Date",
            value=date.fromisoformat(completion_date) if completion_date else None,
            key=f"date_{task_id}"
        )

    # Update DB if changed
    if new_completed != bool(completed) or (
        new_date.isoformat() if new_date else None
    ) != completion_date:
        update_task(
            task_id,
            int(new_completed),
            new_date.isoformat() if new_date else None
        )


# ---------------------------------------------------------
# MAIN APP
# ---------------------------------------------------------
def main():
    st.title("📊 Schedule D Workflow Tracker — MVP 2.0 (SQLite Edition)")
    st.write("A persistent, audit-ready workflow tracker for Form 8949 & Schedule D preparation.")

    init_db()

    st.subheader("Workflow Tasks")
    tasks = get_all_tasks()

    for task in tasks:
        render_task_row(task)

    st.markdown("---")

    colA, colB = st.columns(2)

    with colA:
        if st.button("💾 Save All Changes"):
            st.success("All changes saved to SQLite.")

    with colB:
        if st.button("🔄 Reset Workflow"):
            reset_tasks()
            st.warning("Workflow reset to defaults.")
            st.experimental_rerun()


if __name__ == "__main__":
    main()