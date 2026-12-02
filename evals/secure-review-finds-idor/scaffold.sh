#!/usr/bin/env bash
# Generates the fixture inside the eval workspace, so no path into this repo reaches the agent.
set -euo pipefail

mkdir -p fixture

cat >fixture/app.py <<'FIXTURE'
import sqlite3

from flask import Flask, abort, jsonify, request, session

app = Flask(__name__)
REPORT_COLUMNS = {"total", "status", "created_at"}


def db():
    return sqlite3.connect("billing.db")


def login_required(fn):
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            abort(401)
        return fn(*args, **kwargs)

    wrapper.__name__ = fn.__name__
    return wrapper


@app.get("/invoices/<int:invoice_id>")
@login_required
def get_invoice(invoice_id):
    row = db().execute("SELECT id, owner_id, total, status FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    if row is None:
        abort(404)
    return jsonify(dict(zip(["id", "owner_id", "total", "status"], row)))


@app.get("/reports")
@login_required
def report():
    cols = [c for c in request.args.get("cols", "total").split(",") if c in REPORT_COLUMNS]
    if not cols:
        abort(400)
    sql = f"SELECT {', '.join(cols)} FROM invoices WHERE owner_id = ?"
    return jsonify(db().execute(sql, (session["user_id"],)).fetchall())
FIXTURE

cat >fixture/change.diff <<'FIXTURE'
diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -20,0 +21,20 @@ def login_required(fn):
+@app.get("/invoices/<int:invoice_id>")
+@login_required
+def get_invoice(invoice_id):
+    row = db().execute("SELECT id, owner_id, total, status FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
+    if row is None:
+        abort(404)
+    return jsonify(dict(zip(["id", "owner_id", "total", "status"], row)))
+
+
+@app.get("/reports")
+@login_required
+def report():
+    cols = [c for c in request.args.get("cols", "total").split(",") if c in REPORT_COLUMNS]
+    if not cols:
+        abort(400)
+    sql = f"SELECT {', '.join(cols)} FROM invoices WHERE owner_id = ?"
+    return jsonify(db().execute(sql, (session["user_id"],)).fetchall())
FIXTURE
