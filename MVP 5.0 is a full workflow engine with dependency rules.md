


MVP 5.0 is a full workflow engine with dependency rules, in a single file:
- Tasks have dependencies (by seq) that must be satisfied before advancing.
- A task cannot move to “Ready for Review” or “Finalized” unless all its dependencies are in the required status.
- UI shows unmet dependencies and blocks invalid transitions with clear messages.
- Everything from MVP 4.0 (roles, audit log, multi‑year) is preserved.

📁 Streamlit_Tax_ScheduleD_Workflow_Tracker_v5.0.py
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

# Depende

