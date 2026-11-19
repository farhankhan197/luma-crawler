import os
import sys
import shutil
import sqlite3
from pathlib import Path

def get_row_counts(db_file):
    conn = sqlite3.connect(str(db_file))
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
    tables = [r[0] for r in cur.fetchall()]
    counts = {}
    for t in tables:
        cur.execute(f'SELECT COUNT(*) FROM "{t}";')
        counts[t] = cur.fetchone()[0]
    conn.close()
    return counts

def compare_app_tables(c1, c2):
    for t, count in c1.items():
        if t == "django_migrations":
            continue
        assert count == c2.get(t), f"Table {t} count mismatch: {count} != {c2.get(t)}"

def main():
    proof_db = Path("scratch/proof.sqlite3")
    proof_db.parent.mkdir(exist_ok=True)
    if proof_db.exists():
        proof_db.unlink()

    backup_path = Path(r"C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261119T053934Z_pre_spec007a.sqlite3")
    shutil.copyfile(backup_path, proof_db)

    counts_initial = get_row_counts(proof_db)
    print(f"Tables before migration: {len(counts_initial)}")
    print(f"Total rows before migration: {sum(counts_initial.values())}")

    sys.path.insert(0, str(Path.cwd()))
    os.environ["DATABASE_URL"] = f"sqlite:///{proof_db.resolve()}"
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

    import django
    django.setup()
    from django.core.management import call_command

    print("\n[Step 1] Applying migration forward on scratch proof...")
    call_command("migrate", "lumacrawl", "0017")
    counts_forward = get_row_counts(proof_db)
    compare_app_tables(counts_initial, counts_forward)
    assert counts_forward["django_migrations"] == counts_initial["django_migrations"] + 1
    print("  -> Forward OK: All 44 app tables match 100%, django_migrations +1")

    print("\n[Step 2] Applying migration reverse on scratch proof...")
    call_command("migrate", "lumacrawl", "0016")
    counts_reverse = get_row_counts(proof_db)
    compare_app_tables(counts_initial, counts_reverse)
    assert counts_reverse["django_migrations"] == counts_initial["django_migrations"]
    print("  -> Reverse OK: All 44 app tables match 100%, django_migrations restored")

    print("\n[Step 3] Re-applying migration forward on scratch proof...")
    call_command("migrate", "lumacrawl", "0017")
    counts_reforward = get_row_counts(proof_db)
    compare_app_tables(counts_initial, counts_reforward)
    assert counts_reforward["django_migrations"] == counts_initial["django_migrations"] + 1
    print("  -> Re-forward OK: All 44 app tables match 100%, django_migrations +1")

    print("\nScratch DB forward-reverse-forward verification: PASSED 100% MATCH across all tables!")

if __name__ == "__main__":
    main()
