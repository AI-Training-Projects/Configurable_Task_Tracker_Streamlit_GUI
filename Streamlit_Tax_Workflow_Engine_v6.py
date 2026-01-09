
"""
Streamlit_Tax_Workflow_Engine_v6.py
Created 2026.01.08

"""

import streamlit as st
import sqlite3
import yaml
import json
from datetime import datetime, date
import os

DB_FILE = "workflow_engine_v6.db"

# ---------------------------------------------------------
# CONFIG LOADER
# ---------------------------------------------------------
def load_config(config_path="workflow_config.yaml"):
    with open(config_path, "r") as f:
        return yaml.safe_load(f)

# ---------------------------------------------------------
# DATABASE INITIALIZATION
# ---------------------------------------------------------
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS workflows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            year INTEGER NOT NULL,
            config_json TEXT NOT NULL
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workflow_id INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            task TEXT NOT NULL,
            status TEXT DEFAULT 'Not Started',
            completion_date TEXT,
            notes TEXT,
            FOREIGN KEY (workflow_id) REFERENCES workflows(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            workflow_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            field TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            user_role TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()

# ---------------------------------------------------------
# WORKFLOW CREATION
# ---------------------------------------------------------
def ensure_workflow_exists(name, year, config):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    c.execute("""
        SELECT id FROM workflows
        WHERE name = ? AND year = ?
    """, (name, year))
    row = c.fetchone()

    if row:
        conn.close()
        return row[0]

    # Create workflow
    config_json = json.dumps(config)
    c.execute("""
        INSERT INTO workflows (name, year, config_json)
        VALUES (?, ?, ?)
    """, (name, year, config_json))
    workflow_id = c.lastrowid

    # Create tasks
    for t in config["tasks"]:
        c.execute("""
            INSERT INTO tasks (workflow_id, seq, task)
            VALUES (?, ?, ?)
        """, (workflow_id, t["seq"], t["name"]))

    conn.commit()
    conn.close()
    return workflow_id

# ---------------------------------------------------------
# DATA ACCESS
# ---------------------------------------------------------
def get_tasks(workflow_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        SELECT id, seq, task, status, completion_date, notes
        FROM tasks
        WHERE workflow_id = ?
        ORDER BY seq
    """, (workflow_id,))
    rows = c.fetchall()
    conn.close()
    return rows

def log_change(workflow_id, task_id, field, old, new, role):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        INSERT INTO audit_log (timestamp, workflow_id, task_id, field, old_value, new_value, user_role)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().isoformat(),
        workflow_id,
        task_id,
        field,
        old,
        new,
        role
    ))
    conn.commit()
    conn.close()

def update_task_field(task_id, workflow_id, field, old, new, role):
    if old == new:
        return
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(f"UPDATE tasks SET {field} = ? WHERE id = ?", (new, task_id))
    conn.commit()
    conn.close()
    log_change(workflow_id, task_id, field, old, new, role)

# ---------------------------------------------------------
# WORKFLOW ENGINE LOGIC
# ---------------------------------------------------------
def dependencies_satisfied(seq, desired_status, config, status_map):
    deps = config["dependencies"].get(seq, [])
    if not deps:
        return True, []

    rules = config["dependency_rules"].get(desired_status, {})
    allowed_statuses = rules.get("allowed_statuses", [])

    unmet = []
    for d in deps:
        dep_status = status_map.get(d, "Not Started")
        if dep_status not in allowed_statuses:
            unmet.append((d, dep_status))

    return len(unmet) == 0, unmet

# ---------------------------------------------------------
# UI RENDERING
# ---------------------------------------------------------
def render_task_row(task, workflow_id, config, role, status_map):
    task_id, seq, task_text, status, completion_date, notes = task

    st.write(f"### {seq}. {task_text}")

    col1, col2, col3 = st.columns([0.25, 0.25, 0.5])

    # Allowed statuses based on role
    allowed_statuses = config["roles"][role]["allowed_statuses"]

    # Ensure current status is visible
    if status not in allowed_statuses:
        display_status = allowed_statuses[0]
    else:
        display_status = status

    with col1:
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

    # Dependency enforcement
    if new_status != status:
        ok, unmet = dependencies_satisfied(seq, new_status, config, status_map)
        if not ok:
            st.error(
                f"Cannot move to '{new_status}'. "
                "Unmet dependencies: " +
                ", ".join([f"Task {d} ({s})" for d, s in unmet])
            )
            st.stop()
        else:
            update_task_field(task_id, workflow_id, "status", status, new_status, role)

    # Always allow notes + date
    update_task_field(task_id, workflow_id, "completion_date", completion_date, new_date.isoformat() if new_date else None, role)
    update_task_field(task_id, workflow_id, "notes", notes, new_notes, role)

# ---------------------------------------------------------
# MAIN APP
# ---------------------------------------------------------
def main():
    st.title("⚙️ Config‑Driven Workflow Engine — MVP 6.0")
    st.write("Reusable engine for tax workflows, audit responses, and consulting processes.")

    init_db()

    # Load config
    config_file = st.sidebar.text_input("Config File", "workflow_config.yaml")
    config = load_config(config_file)

    # Role selection
    role = st.sidebar.radio("Role", list(config["roles"].keys()))

    # Workflow selection
    workflow_name = st.sidebar.text_input("Workflow Name", config.get("name", "Schedule D Workflow"))
    year = st.sidebar.number_input("Tax Year", min_value=2000, max_value=2100, value=date.today().year)

    workflow_id = ensure_workflow_exists(workflow_name, year, config)

    st.subheader(f"{workflow_name} — {year} ({role})")

    tasks = get_tasks(workflow_id)
    status_map = {seq: status for (_, seq, _, status, _, _) in tasks}

    for task in tasks:
        render_task_row(task, workflow_id, config, role, status_map)
        status_map = {seq: status for (_, seq, _, status, _, _) in get_tasks(workflow_id)}

    st.markdown("---")

    if st.button("📤 Export Audit Log"):
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("""
            SELECT timestamp, task_id, field, old_value, new_value, user_role
            FROM audit_log
            WHERE workflow_id = ?
            ORDER BY timestamp
        """, (workflow_id,))
        rows = c.fetchall()
        conn.close()

        filename = f"audit_log_{workflow_name}_{year}.csv"
        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "task_id", "field", "old_value", "new_value", "user_role"])
            writer.writerows(rows)

        st.success(f"Audit log exported to {filename}")
        with open(filename, "rb") as f:
            st.download_button("⬇️ Download Audit Log CSV", f, filename, "text/csv")


if __name__ == "__main__":
    main()