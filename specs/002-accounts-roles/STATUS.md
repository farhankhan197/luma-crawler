# Spec 002 status

Status: draft; implementation has not started.

The owner asked to start Spec 002 after closing the pending Spec 001 work. Spec 001's approved active database updates are complete and verified. This folder contains the proposed requirements, plan, and task breakdown.

No application code, model, migration, or active data was changed for Spec 002. The supplied plan requires the owner to review `plan.md` before work that changes models or touches security/account behavior. The referenced `docs/crawler-spec.md` and `docs/platform-plan.md` are not present in the workspace, so the proposed UI scope is based on the Spec 002 summary in `docs/spec-driven-plan.md` and needs confirmation against the original platform plan.

## Verification

Planning-only files; no Spec 002 implementation tests exist yet. Spec 001 final checks after its active updates:

```text
python -m pytest -q: 92 passed
python manage.py check: no issues
python manage.py makemigrations --check --dry-run: no changes detected
python scripts/check_secrets.py: passed
Ruff on changed Python files: passed
scripts/test_restore.sh <pre-update backup>: 19 tables; integrity_check=ok
```

## Next step

Owner reviews `plan.md`, supplies or confirms the missing source documents, and answers the four decisions listed there. After approval, implement test-first in the order in `tasks.md`. Do not mark this spec accepted; acceptance belongs to the owner.
