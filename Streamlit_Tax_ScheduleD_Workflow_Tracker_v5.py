
# Filename: 

"""
MVP 5.0 is a full workflow engine with dependency rules
"""
import streamlit as st
import sqlite3
from datetime import datetime, date
import csv
import os
import json

DB_FILE = "schedule_d_workflow_v5.db"

STATUS_OPTIONS = [
    "Not Started",
    "In Progress",
    "Ready for Review",
    "Finalized"
]

# Dependencies by seq:
# e.g., task 6 depends on 4 and 5 being at least "In Progress" or "Ready for Review"/"Finalized"
TASK_DEPENDENCIES = {
    3: [1, 2],   # Normalize data depends on collecting 1099-B and CSVs
    4: [3],      # Compute holding periods depends on normalized data
    5: [3],      # Covered vs non-covered depends on normalized data
    6: [4, 5],   # Assign categories depends on term + covered status
    7: [6],      # Group by category depends on categories
    8: [7],      # Summarize totals depends on grouping
    9: [8],      # Prepare 8949 pages depends on summaries
    10: [9],     # Transfer to Schedule D depends on 8949 pages
    11: [10],    # Attach broker statements depends on Schedule D transfer
    12: [10, 11] # Finalize workpapers depends on transfer + attachments
}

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
            dependencies TEXT,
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

        tasks_to_insert = []
        for seq, task in DEFAULT_TASKS:
            deps = TASK_DEPENDENCIES.get(seq, [])
            deps_json = json.dumps(deps)
            tasks_to_insert.append(
                (year_id, seq, task, "Not Started", 0, None, "", deps_json)
            )

        c.executemany("""
            INSERT INTO tasks (year_id, seq, task, status, completed, completion_date, notes, dependencies)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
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


def get_tasks_for_year(year_id: int):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        SELECT id, seq, task, status, completed, completion_date, notes, dependencies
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
    tasks_to_insert = []
    for seq, task in DEFAULT_TASKS:
        deps = TASK_DEPENDENCIES.get(seq, [])
        deps_json = json.dumps(deps)
        tasks_to_insert.append(
            (year_id, seq, task, "Not Started", 0, None, "", deps_json)
        )
    c.executemany("""
        INSERT INTO tasks (year_id, seq, task, status, completed, completion_date, notes, dependencies)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, tasks_to_insert)
    conn.commit()
    conn.close()


def get_task_status_map(year_id: int):
    """Return {seq: status} for all tasks in a year."""
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        SELECT seq, status
        FROM tasks
        WHERE year_id = ?
    """, (year_id,))
    rows = c.fetchall()
    conn.close()
    return {seq: status for seq, status in rows}


# ---------------------------------------------------------
# WORKFLOW / DEPENDENCY LOGIC
# ---------------------------------------------------------
def dependencies_satisfied(task_seq, desired_status, status_map):
    """
    Enforce dependency rules:
    - To move to 'Ready for Review' or 'Finalized', all dependencies must be at least 'In Progress'
      and typically 'Ready for Review' or 'Finalized' depending on how strict you want it.
    For MVP 5.0:
      - To move to 'Ready for Review': all deps must be at least 'In Progress'
      - To move to 'Finalized': all deps must be 'Finalized'
    """
    deps = TASK_DEPENDENCIES.get(task_seq, [])
    if not deps:
        return True, []

    unmet = []

    if desired_status == "Ready for Review":
        allowed_statuses = ["In Progress", "Ready for Review", "Finalized"]
        for d in deps:
            dep_status = status_map.get(d, "Not Started")
            if dep_status not in allowed_statuses:
                unmet.append((d, dep_status))

    elif desired_status == "Finalized":
        for d in deps:
            dep_status = status_map.get(d, "Not Started")
            if dep_status != "Finalized":
                unmet.append((d, dep_status))

    # For Not Started / In Progress, no dependency enforcement
    else:
        return True, []

    return len(unmet) == 0, unmet


# ---------------------------------------------------------
# UI COMPONENTS
# ---------------------------------------------------------
def render_task_row(task, year_id, user_role, status_map):
    task_id, seq, task_text, status, completed, completion_date, notes, deps_json = task
    deps = json.loads(deps_json) if deps_json else []

    st.write(f"### {seq}. {task_text}")

    if deps:
        dep_str = ", ".join(str(d) for d in deps)
        st.caption(f"Dependencies: tasks {dep_str}")

    col1, col2, col3 = st.columns([0.25, 0.25, 0.5])

    # Status dropdown with role-based restrictions
    with col1:
        if user_role == "Preparer":
            allowed_statuses = ["Not Started", "In Progress", "Ready for Review"]
        elif user_role == "Reviewer":
            allowed_statuses = ["Ready for Review", "Finalized"]
        else:
            allowed_statuses = STATUS_OPTIONS

        # Ensure current status is in allowed list for display
        if status not in allowed_statuses:
            display_status = allowed_statuses[0]
        else:
            display_status = status

        new_status = st.selectbox(
            "Status",
            options=allowed_statuses,
            index=allowed_statuses.index(display_status),
            key=f"status_{task_id}"
        )

    with col2:
        new_date = st.date_input(
            "Completion Date",
            value=date.fromisoformat(completion_date) if completion_date else None,
            key=f"date_{task_id}"
        )

    with col3:
        new_notes = st.text_area(
            "Notes",
            value=notes or "",
            key=f"notes_{task_id}"
        )

    # Enforce dependency rules on status change
    if new_status != status:
        ok, unmet = dependencies_satisfied(seq, new_status, status_map)
        if not ok:
            st.error(
                "Cannot change status to "
                f"'{new_status}' because the following dependencies are not satisfied: "
                + ", ".join([f"Task {d} ({s})" for d, s in unmet])
            )
            # Reset UI to old status visually
            st.stop()
        else:
            update_task_field(task_id, year_id, "status", status, new_status, user_role)

    # Completion date and notes always allowed
    new_date_str = new_date.isoformat() if new_date else None
    update_task_field(task_id, year_id, "completion_date", completion_date, new_date_str, user_role)
    update_task_field(task_id, year_id, "notes", notes, new_notes, user_role)


# ---------------------------------------------------------
# MAIN APP
# ---------------------------------------------------------
def main():
    st.title("📊 Schedule D Workflow Tracker — MVP 5.0")
    st.write("Full workflow engine with dependency rules, roles, audit log, and multi-year support.")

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
    status_map = get_task_status_map(selected_year_id)

    for task in tasks:
        render_task_row(task, selected_year_id, user_role, status_map)
        # Refresh status_map after each potential change
        status_map = get_task_status_map(selected_year_id)

    st.markdown("---")

    col1, col2, col3 = st.columns(3)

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

    with col3:
        if st.button("📤 Export Workflow CSV"):
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute("""
                SELECT seq, task, status, completion_date, notes
                FROM tasks
                WHERE year_id = ?
                ORDER BY seq
            """, (selected_year_id,))
            rows = c.fetchall()
            conn.close()

            filename = f"ScheduleD_Workflow_{selected_year}.csv"
            with open(filename, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["seq", "task", "status", "completion_date", "notes"])
                writer.writerows(rows)

            st.success(f"Workflow exported to {filename}")
            with open(filename, "rb") as f:
                st.download_button("⬇️ Download Workflow CSV", f, filename, "text/csv")


if __name__ == "__main__":
    main()