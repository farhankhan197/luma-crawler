import os
import shutil
import sqlite3
import sys

sys.path.insert(0, os.path.abspath("."))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from django.core.management import call_command
from django.conf import settings
from django.db import connection, connections

def get_counts(db_path):
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    counts = {}
    for table in ["accounts_instagrampage", "lumacrawl_post", "lumacrawl_instagrampost", "lumacrawl_event", "lumacrawl_host"]:
        try:
            cur.execute(f"SELECT count(*) FROM {table}")
            counts[table] = cur.fetchone()[0]
        except Exception as e:
            counts[table] = f"Error: {e}"
    # Check post states
    try:
        cur.execute("SELECT state, count(*) FROM lumacrawl_post GROUP BY state")
        counts["post_states"] = cur.fetchall()
    except Exception as e:
        counts["post_states"] = f"Error: {e}"
    con.close()
    return counts

def run_proof():
    proof_db = os.path.abspath("scratch/proof.sqlite3")
    if os.path.exists(proof_db):
        os.remove(proof_db)
    
    print(f"1. Copying db.sqlite3 to {proof_db}...")
    shutil.copyfile("db.sqlite3", proof_db)
    
    baseline_counts = get_counts(proof_db)
    print("Baseline counts on disposable copy:", baseline_counts)

    # Point django default connection to proof_db
    settings.DATABASES['default']['NAME'] = proof_db
    connections.close_all()

    print("\n2. Applying migrations forward on disposable copy...")
    call_command("migrate", interactive=False)
    forward_counts = get_counts(proof_db)
    print("Post-forward counts:", forward_counts)

    print("\n3. Reversing migrations on disposable copy (lumacrawl -> 0015, accounts -> 0003)...")
    call_command("migrate", "lumacrawl", "0015", interactive=False)
    call_command("migrate", "accounts", "0003", interactive=False)
    reverse_counts = get_counts(proof_db)
    print("Post-reverse counts:", reverse_counts)

    print("\n4. Reapplying migrations forward on disposable copy...")
    call_command("migrate", interactive=False)
    reforward_counts = get_counts(proof_db)
    print("Post-reforward counts:", reforward_counts)

    assert baseline_counts["accounts_instagrampage"] == forward_counts["accounts_instagrampage"] == reforward_counts["accounts_instagrampage"]
    assert baseline_counts["lumacrawl_post"] == forward_counts["lumacrawl_post"] == reforward_counts["lumacrawl_post"]
    assert baseline_counts["post_states"] == forward_counts["post_states"] == reforward_counts["post_states"]
    assert baseline_counts["lumacrawl_event"] == forward_counts["lumacrawl_event"] == reforward_counts["lumacrawl_event"]
    print("\nPROOFS PASSED: Disposable copy migration forward -> reverse -> forward succeeded without data loss!")

if __name__ == "__main__":
    run_proof()
