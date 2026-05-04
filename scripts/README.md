# Backend Scripts

Utility scripts are grouped here to keep `backend/` root clean.

## Database Helpers

- `create_all_tables.py`
- `check_tables.py`
- `migrate_outbox.py`
- `migrate_postgres.py`

## Diagnostics

- `diagnose_imports.py`
- `test_real_db.py`

Run scripts from `backend/`, for example:

```powershell
python scripts/diagnose_imports.py
python scripts/migrate_outbox.py
```
