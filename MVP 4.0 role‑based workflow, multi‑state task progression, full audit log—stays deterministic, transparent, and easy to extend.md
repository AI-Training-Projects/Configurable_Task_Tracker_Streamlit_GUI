
MVP 4.0 introduces role-based workflow, multi-state task progression, and a full audit log—all in a way that stays deterministic, transparent, and easy to extend.

Below is the complete MVP 4.0 application with:
✔ Reviewer/Preparer Workflow

Each task now has a status field with four states:
- Not Started
- In Progress
- Ready for Review
- Finalized
✔ Audit Log Table

Every change to:
- status
- completion date
- notes
- completed flag
…is written to a timestamped audit log with:
- task_id
- old_value
- new_value
- field_name
- timestamp
- user_role (preparer or reviewer)
✔ Role Selector

A sidebar toggle lets you operate as:
- Preparer
- Reviewer

Each role can update different fields:
- Preparer: Not Started → In Progress → Ready for Review
- Reviewer: Ready for Review → Finalized
- Both can add notes
- All changes are logged
✔ Multi‑year support (from MVP 3.0) retained
✔ CSV export retained
✔ SQLite persistence retained
