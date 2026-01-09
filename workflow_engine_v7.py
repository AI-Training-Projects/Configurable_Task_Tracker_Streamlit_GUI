"""
# Config-Driven Workflow Engine
# Filename: workflow_engine_v7.py 
# Updated: 2026.01.08
# run command >> streamlit run workflow_engine_v7.py
# ---------------------------------------------------------

This is a single-file, config-driven MVP 7.0 Streamlit workflow engine with:

- Three pages: Workflow, Configuration, Instructions
- Title, roles, statuses, transitions, dependencies, dependency rules all driven by YAML config
- More forgiving dependency logic (no rules ⇒ no blocking)
- Optional transition enforcement
- SQLite persistence + audit log

"""


import streamlit as st
import sqlite3
import yaml
import json
from datetime import datetime, date
import os
import csv

DB_FILE = "workflow_engine_mvp7.db"
DEFAULT_CONFIG_PATH = "workflow_config.yaml"

# ---------------------------------------------------------
# CONFIG HANDLING
# ---------------------------------------------------------
def load_config_from_file(path: str):
    if not os.path.exists(path):
        st.warning(f"Config file not found at: {path}")
        return None
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_config_to_file(path: str, config_text: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(config_text)


def get_active_config():
    # Priority: session override > file
    if "config_override" in st.session_state and st.session_state["config_override"]:
        return st.session_state["config_override"]
    path = st.session_state.get("config_path", DEFAULT_CONFIG_PATH)
    cfg = load_config_from_file(path)
    return cfg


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
# WORKFLOW CREATION / ACCESS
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

    config_json = json.dumps(config)
    c.execute("""
        INSERT INTO workflows (name, year, config_json)
        VALUES (?, ?, ?)
    """, (name, year, config_json))
    workflow_id = c.lastrowid

    for t in config["tasks"]:
        c.execute("""
            INSERT INTO tasks (workflow_id, seq, task)
            VALUES (?, ?, ?)
        """, (workflow_id, t["seq"], t["name"]))

    conn.commit()
    conn.close()
    return workflow_id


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
# ENGINE LOGIC
# ---------------------------------------------------------
def get_status_map(tasks):
    return {seq: status for (_, seq, _, status, _, _) in tasks}


def dependencies_satisfied(seq, desired_status, config, status_map):
    deps_cfg = config.get("dependencies", {})
    deps = deps_cfg.get(seq, [])
    if not deps:
        return True, []

    dep_rules_cfg = config.get("dependency_rules", {})
    rules = dep_rules_cfg.get(desired_status, {})
    allowed_statuses = rules.get("allowed_statuses", [])

    # If no rule defined for this status, do not enforce dependencies
    if not allowed_statuses:
        return True, []

    unmet = []
    for d in deps:
        dep_status = status_map.get(d, "Not Started")
        if dep_status not in allowed_statuses:
            unmet.append((d, dep_status))

    return len(unmet) == 0, unmet


def transition_allowed(current_status, desired_status, config):
    transitions = config.get("transitions", {})
    allowed_next = transitions.get(current_status, [])
    if not allowed_next:
        # If no transitions defined for this status, allow any move
        return True
    return desired_status in allowed_next


# ---------------------------------------------------------
# UI: WORKFLOW PAGE
# ---------------------------------------------------------
def render_task_row(task, workflow_id, config, role, status_map):
    task_id, seq, task_text, status, completion_date, notes = task

    st.write(f"### {seq}. {task_text}")

    col1, col2, col3 = st.columns([0.25, 0.25, 0.5])

    roles_cfg = config.get("roles", {})
    role_cfg = roles_cfg.get(role, {})
    allowed_statuses = role_cfg.get("allowed_statuses", [])

    if not allowed_statuses:
        allowed_statuses = sorted(list({status} | set(status_map.values())))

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

    # Enforce transitions
    if new_status != status:
        if not transition_allowed(status, new_status, config):
            st.error(f"Transition from '{status}' to '{new_status}' is not allowed by config.")
            st.stop()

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

    update_task_field(
        task_id,
        workflow_id,
        "completion_date",
        completion_date,
        new_date.isoformat() if new_date else None,
        role
    )
    update_task_field(
        task_id,
        workflow_id,
        "notes",
        notes,
        new_notes,
        role
    )


def workflow_page():
    config = get_active_config()
    if not config:
        st.error("No valid configuration loaded. Go to the Configuration page first.")
        return

    ui_cfg = config.get("ui", {})
    title = ui_cfg.get("title", "Config‑Driven Workflow Engine — MVP 7.0")
    st.title(title)

    init_db()

    role_names = list(config.get("roles", {}).keys())
    if not role_names:
        role_names = ["User"]
    role = st.sidebar.radio("Role", role_names)

    default_name = config.get("name", "Workflow")
    workflow_name = st.sidebar.text_input("Workflow Name", default_name)
    year = st.sidebar.number_input("Year", min_value=2000, max_value=2100, value=date.today().year)

    workflow_id = ensure_workflow_exists(workflow_name, year, config)

    st.subheader(f"{workflow_name} — {year} ({role})")

    tasks = get_tasks(workflow_id)
    status_map = get_status_map(tasks)

    for task in tasks:
        render_task_row(task, workflow_id, config, role, status_map)
        tasks = get_tasks(workflow_id)
        status_map = get_status_map(tasks)

    st.markdown("---")

    col1, col2 = st.columns(2)

    with col1:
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

    with col2:
        if st.button("📤 Export Workflow CSV"):
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            c.execute("""
                SELECT seq, task, status, completion_date, notes
                FROM tasks
                WHERE workflow_id = ?
                ORDER BY seq
            """, (workflow_id,))
            rows = c.fetchall()
            conn.close()

            filename = f"workflow_{workflow_name}_{year}.csv"
            with open(filename, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["seq", "task", "status", "completion_date", "notes"])
                writer.writerows(rows)

            st.success(f"Workflow exported to {filename}")
            with open(filename, "rb") as f:
                st.download_button("⬇️ Download Workflow CSV", f, filename, "text/csv")


# ---------------------------------------------------------
# UI: CONFIGURATION PAGE
# ---------------------------------------------------------
def configuration_page():
    st.title("Configuration")

    if "config_path" not in st.session_state:
        st.session_state["config_path"] = DEFAULT_CONFIG_PATH

    config_path = st.text_input("Config File Path", st.session_state["config_path"])
    st.session_state["config_path"] = config_path

    col1, col2 = st.columns(2)

    with col1:
        if st.button("Load Config from File"):
            cfg = load_config_from_file(config_path)
            if cfg:
                st.session_state["config_override"] = cfg
                st.success("Config loaded into session.")
            else:
                st.error("Failed to load config.")

    with col2:
        uploaded = st.file_uploader("Upload YAML Config", type=["yaml", "yml"])
        if uploaded is not None:
            cfg_text = uploaded.read().decode("utf-8")
            try:
                cfg = yaml.safe_load(cfg_text)
                st.session_state["config_override"] = cfg
                st.success("Uploaded config loaded into session.")
            except Exception as e:
                st.error(f"Error parsing uploaded config: {e}")

    st.markdown("---")

    current_cfg = get_active_config()
    if current_cfg:
        cfg_text = yaml.safe_dump(current_cfg, sort_keys=False, allow_unicode=True)
    else:
        cfg_text = "# No config loaded"

    edited_text = st.text_area("Edit Config (YAML)", cfg_text, height=400)

    col3, col4 = st.columns(2)

    with col3:
        if st.button("Apply Config to Session"):
            try:
                cfg = yaml.safe_load(edited_text)
                st.session_state["config_override"] = cfg
                st.success("Config applied to session.")
            except Exception as e:
                st.error(f"Error parsing YAML: {e}")

    with col4:
        if st.button("Save Config to File"):
            try:
                save_config_to_file(config_path, edited_text)
                st.success(f"Config saved to {config_path}")
            except Exception as e:
                st.error(f"Error saving config: {e}")


# ---------------------------------------------------------
# UI: INSTRUCTIONS PAGE
# ---------------------------------------------------------
def instructions_page():
    st.title("Instructions")

    st.markdown("""
### Overview

This application is a **config‑driven workflow engine**.  
You define your workflows in a YAML configuration file, and the engine:

- Creates tasks
- Enforces dependencies
- Enforces role‑based status changes
- Logs all changes for auditability

---

### 1. Tasks

In the config:

```yaml
tasks:
  - seq: 1
    name: "Collect all 1099-B forms"
  - seq: 2
    name: "Download broker CSV files"
    
  - 
""")

