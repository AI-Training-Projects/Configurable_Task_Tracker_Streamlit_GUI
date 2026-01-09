
# Filename: Streamlit_Tax_ScheduleD_Workflow_Tracker_v3.py

"""
- Multi‑year support (track tasks per tax year)
- Notes field per task (for exceptions, links, comments)
- Quick year selector + “Add Year” control
- CSV export of the current year’s workflo
"""


import streamlit as st
import sqlite3
from datetime import date
import csv
import os

DB_FILE = "schedule_d_workflow_v3.db"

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

    # Tax years table
    c.execute("""
        CREATE TABLE IF NOT EXISTS tax_years (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year INTEGER NOT NULL UNIQUE
        )
    """)

    # Tasks table (per year)
    c.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year_id INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            task TEXT NOT NULL,
            completed INTEGER DEFAULT 0,
            completion_date TEXT,
            notes TEXT,
            FOREIGN KEY (year_id) REFERENCES tax_years(id)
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
        # Insert year
        c.execute("INSERT INTO tax_years (year) VALUES (?)", (year,))
        year_id = c.lastrowid

        # Populate default tasks for this year
        tasks_to_insert = [
            (year_id, seq, task, 0, None, "")
            for seq, task in DEFAULT_TASKS
        ]
        c.executemany("""
            INSERT INTO tasks (year_id, seq, task, completed, completion_date, notes)
            VALUES (?, ?, ?, ?, ?, ?)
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
        SELECT id, seq, task, completed, completion_date, notes
        FROM tasks
        WHERE year_id = ?
        ORDER BY seq
    """, (year_id,))
    rows = c.fetchall()
    conn.close()
    return rows


def update_task(task_id, completed, completion_date, notes):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        UPDATE tasks
        SET completed = ?, completion_date = ?, notes = ?
        WHERE id = ?
    """, (completed, completion_date, notes, task_id))
    conn.commit()
    conn.close()


def reset_tasks_for_year(year_id: int):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM tasks WHERE year_id = ?", (year_id,))
    tasks_to_insert = [
        (year_id, seq, task, 0, None, "")
        for seq, task in DEFAULT_TASKS
    ]
    c.executemany("""
        INSERT INTO tasks (year_id, seq, task, completed, completion_date, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, tasks_to_insert)
    conn.commit()
    conn.close()


def export_tasks_to_csv(year_id: int, year: int, filename: str):
    tasks = get_tasks_for_year(year_id)
    fieldnames = ["seq", "task", "completed", "completion_date", "notes"]

    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for t in tasks:
            task_id, seq, task, completed, completion_date, notes = t
            writer.writerow({
                "seq": seq,
                "task": task,
                "completed": bool(completed),
                "completion_date": completion_date or "",
                "notes": notes or "",
            })


# ---------------------------------------------------------
# UI COMPONENTS
# ---------------------------------------------------------
def render_task_row(task):
    task_id, seq, task_text, completed, completion_date, notes = task

    col1, col2 = st.columns([0.1, 0.9])
    with col1:
        new_completed = st.checkbox(
            "",
            value=bool(completed),
            key=f"chk_{task_id}"
        )
    with col2:
        st.write(f"**{seq}. {task_text}**")

        colA, colB = st.columns([0.4, 0.6])
        with colA:
            new_date = st.date_input(
                "Completion Date",
                value=date.fromisoformat(completion_date) if completion_date else None,
                key=f"date_{task_id}"
            )
        with colB:
            new_notes = st.text_input(
                "Notes",
                value=notes or "",
                key=f"notes_{task_id}"
            )

    new_date_str = new_date.isoformat() if new_date else None

    if (
        new_completed != bool(completed)
        or new_date_str != completion_date
        or (new_notes or "") != (notes or "")
    ):
        update_task(
            task_id,
            int(new_completed),
            new_date_str,
            new_notes,
        )


# ---------------------------------------------------------
# MAIN APP
# ---------------------------------------------------------
def main():
    st.title("📊 Schedule D Workflow Tracker — MVP 3.0")
    st.write("Multi-year, note-enabled, exportable workflow tracker for Form 8949 & Schedule D.")

    init_db()

    # Year selection / creation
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

    st.sidebar.markdown("---")
    new_year_input = st.sidebar.number_input(
        "Add New Tax Year",
        min_value=2000,
        max_value=2100,
        value=current_year,
        step=1
    )
    if st.sidebar.button("➕ Create/Load Year"):
        ensure_year_exists(int(new_year_input))
        st.sidebar.success(f"Year {int(new_year_input)} ready.")
        st.experimental_rerun()

    st.subheader(f"Workflow Tasks — Tax Year {selected_year}")
    tasks = get_tasks_for_year(selected_year_id)

    for task in tasks:
        render_task_row(task)

    st.markdown("---")

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("💾 Save Snapshot"):
            st.success("All changes are already persisted to SQLite.")

    with col2:
        if st.button("🔄 Reset This Year"):
            reset_tasks_for_year(selected_year_id)
            st.warning(f"Workflow for {selected_year} reset to defaults.")
            st.experimental_rerun()

    with col3:
        export_filename = f"ScheduleD_Workflow_{selected_year}.csv"
        if st.button("📤 Export to CSV"):
            export_tasks_to_csv(selected_year_id, selected_year, export_filename)
            st.success(f"Exported to {export_filename}")
            if os.path.exists(export_filename):
                with open(export_filename, "rb") as f:
                    st.download_button(
                        label="⬇️ Download CSV",
                        data=f,
                        file_name=export_filename,
                        mime="text/csv"
                    )


if __name__ == "__main__":
    main()