"""
database.py — Nexus 5.6
Builds on 5.4. Auto-creates/upgrades nexus5.db on first run — safe on top of any earlier version.
"""

import sqlite3
from datetime import datetime, date, timedelta

DB_PATH = "nexus5.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT 'New Chat',
        created TEXT NOT NULL, updated TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL,
        role TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL,
        FOREIGN KEY (conversation_id) REFERENCES conversations(id))""")

    c.execute("""CREATE TABLE IF NOT EXISTS memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT, note TEXT NOT NULL, created TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL,
        extracted_text TEXT NOT NULL, uploaded TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS deadlines (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, due_date TEXT NOT NULL, created TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS file_chunks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, file_id INTEGER NOT NULL, chunk_text TEXT NOT NULL,
        FOREIGN KEY (file_id) REFERENCES files(id))""")

    c.execute("""CREATE TABLE IF NOT EXISTS usage_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, input_tokens INTEGER NOT NULL,
        output_tokens INTEGER NOT NULL, created TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS px_classes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created TEXT NOT NULL, order_index INTEGER DEFAULT 0)""")

    c.execute("""CREATE TABLE IF NOT EXISTS px_assignments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER NOT NULL, name TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Not Started', date_handed_out TEXT, date_due TEXT,
        date_completed TEXT, date_graded TEXT, level TEXT NOT NULL DEFAULT 'Medium',
        grade TEXT, notes TEXT, created TEXT NOT NULL,
        FOREIGN KEY (class_id) REFERENCES px_classes(id))""")

    c.execute("""CREATE TABLE IF NOT EXISTS file_categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created TEXT NOT NULL, order_index INTEGER DEFAULT 0)""")

    c.execute("""CREATE TABLE IF NOT EXISTS links (
        id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, description TEXT, created TEXT NOT NULL)""")

    # NEW (5.6)
    c.execute("""CREATE TABLE IF NOT EXISTS px_categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER NOT NULL, name TEXT NOT NULL,
        weight_percent REAL DEFAULT 0, created TEXT NOT NULL, order_index INTEGER DEFAULT 0,
        FOREIGN KEY (class_id) REFERENCES px_classes(id))""")

    c.execute("""CREATE TABLE IF NOT EXISTS exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, exam_date TEXT NOT NULL, created TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS schedule_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL, mime_type TEXT NOT NULL,
        file_base64 TEXT NOT NULL, uploaded TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS daily_brief (
        id INTEGER PRIMARY KEY CHECK (id = 1), brief_date TEXT, content TEXT)""")

    conn.commit()

    # ── MIGRATIONS ──
    c.execute("PRAGMA table_info(conversations)")
    conv_cols = [row[1] for row in c.fetchall()]
    if "project_id" not in conv_cols:
        c.execute("ALTER TABLE conversations ADD COLUMN project_id INTEGER")
        conn.commit()
    if "order_index" not in conv_cols:
        c.execute("ALTER TABLE conversations ADD COLUMN order_index INTEGER DEFAULT 0")
        conn.commit()
        rows = c.execute("SELECT id FROM conversations ORDER BY updated DESC").fetchall()
        for idx, row in enumerate(rows):
            c.execute("UPDATE conversations SET order_index = ? WHERE id = ?", (idx, row[0]))
        conn.commit()
    if "kind" not in conv_cols:
        c.execute("ALTER TABLE conversations ADD COLUMN kind TEXT DEFAULT 'main'")
        conn.commit()

    c.execute("PRAGMA table_info(projects)")
    proj_cols = [row[1] for row in c.fetchall()]
    if "order_index" not in proj_cols:
        c.execute("ALTER TABLE projects ADD COLUMN order_index INTEGER DEFAULT 0")
        conn.commit()
        rows = c.execute("SELECT id FROM projects ORDER BY created ASC").fetchall()
        for idx, row in enumerate(rows):
            c.execute("UPDATE projects SET order_index = ? WHERE id = ?", (idx, row[0]))
        conn.commit()

    c.execute("PRAGMA table_info(files)")
    file_cols = [row[1] for row in c.fetchall()]
    for col, ddl in [("file_type", "TEXT DEFAULT 'text'"), ("mime_type", "TEXT"),
                      ("image_base64", "TEXT"), ("category_id", "INTEGER")]:
        if col not in file_cols:
            c.execute(f"ALTER TABLE files ADD COLUMN {col} {ddl}")
            conn.commit()

    c.execute("PRAGMA table_info(px_assignments)")
    px_cols = [row[1] for row in c.fetchall()]
    if "category_id" not in px_cols:
        c.execute("ALTER TABLE px_assignments ADD COLUMN category_id INTEGER")
        conn.commit()

    conn.close()
    print("[Nexus 5.6] Database ready.")


# ── CONVERSATIONS ──
def create_conversation(title="New Chat", kind="main"):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    min_row = c.execute("SELECT COALESCE(MIN(order_index), 0) as m FROM conversations").fetchone()
    new_order = min_row["m"] - 1
    c.execute("INSERT INTO conversations (title, created, updated, order_index, kind) VALUES (?, ?, ?, ?, ?)",
              (title, now, now, new_order, kind))
    conv_id = c.lastrowid
    conn.commit(); conn.close()
    return conv_id


def get_all_conversations(kind="main"):
    conn = get_db()
    rows = conn.execute("SELECT * FROM conversations WHERE kind = ? ORDER BY order_index ASC", (kind,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_conversation(conv_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_conversation_title(conv_id, title):
    now = datetime.utcnow().isoformat()
    conn = get_db()
    conn.execute("UPDATE conversations SET title = ?, updated = ? WHERE id = ?", (title, now, conv_id))
    conn.commit(); conn.close()


def delete_conversation(conv_id):
    conn = get_db()
    conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
    conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    conn.commit(); conn.close()


def touch_conversation(conv_id):
    now = datetime.utcnow().isoformat()
    conn = get_db()
    conn.execute("UPDATE conversations SET updated = ? WHERE id = ?", (now, conv_id))
    conn.commit(); conn.close()


def set_conversation_project(conv_id, project_id):
    conn = get_db()
    conn.execute("UPDATE conversations SET project_id = ? WHERE id = ?", (project_id, conv_id))
    conn.commit(); conn.close()


def swap_conversation_order(id_a, id_b):
    conn = get_db()
    row_a = conn.execute("SELECT order_index FROM conversations WHERE id = ?", (id_a,)).fetchone()
    row_b = conn.execute("SELECT order_index FROM conversations WHERE id = ?", (id_b,)).fetchone()
    if row_a and row_b:
        conn.execute("UPDATE conversations SET order_index = ? WHERE id = ?", (row_b["order_index"], id_a))
        conn.execute("UPDATE conversations SET order_index = ? WHERE id = ?", (row_a["order_index"], id_b))
        conn.commit()
    conn.close()


# ── MESSAGES ──
def save_message(conv_id, role, content):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    c.execute("INSERT INTO messages (conversation_id, role, content, created) VALUES (?, ?, ?, ?)",
              (conv_id, role, content, now))
    msg_id = c.lastrowid
    conn.commit(); conn.close()
    return msg_id


def get_messages(conv_id):
    conn = get_db()
    rows = conn.execute("SELECT id, role, content, created FROM messages WHERE conversation_id = ? ORDER BY id ASC",
                         (conv_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_messages_for_api(conv_id):
    msgs = get_messages(conv_id)
    return [{"role": m["role"], "content": m["content"]} for m in msgs]


def delete_messages_from(conv_id, message_id):
    conn = get_db()
    conn.execute("DELETE FROM messages WHERE conversation_id = ? AND id >= ?", (conv_id, message_id))
    conn.commit(); conn.close()


# ── MEMORY ──
def save_memory(note):
    now = datetime.utcnow().isoformat()
    conn = get_db()
    conn.execute("INSERT INTO memory (note, created) VALUES (?, ?)", (note, now))
    conn.commit(); conn.close()


def get_all_memory():
    conn = get_db()
    rows = conn.execute("SELECT * FROM memory ORDER BY created DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_memory(mem_id, note):
    conn = get_db()
    conn.execute("UPDATE memory SET note = ? WHERE id = ?", (note, mem_id))
    conn.commit(); conn.close()


def delete_memory(mem_id):
    conn = get_db()
    conn.execute("DELETE FROM memory WHERE id = ?", (mem_id,))
    conn.commit(); conn.close()


def build_memory_prompt():
    notes = get_all_memory()
    if not notes:
        return ""
    lines = "\n".join(f"- {n['note']}" for n in notes)
    return f"\n\nLONG-TERM MEMORY (things you remember about this student):\n{lines}"


# ── FILES ──
def save_file(filename, extracted_text, category_id=None):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    c.execute("INSERT INTO files (filename, extracted_text, uploaded, file_type, category_id) VALUES (?, ?, ?, 'text', ?)",
              (filename, extracted_text, now, category_id))
    file_id = c.lastrowid
    chunk_size = 800
    for i in range(0, len(extracted_text), chunk_size):
        chunk = extracted_text[i:i + chunk_size]
        if chunk.strip():
            c.execute("INSERT INTO file_chunks (file_id, chunk_text) VALUES (?, ?)", (file_id, chunk))
    conn.commit(); conn.close()
    return file_id


def save_image_file(filename, image_base64, mime_type, category_id=None):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    c.execute("""INSERT INTO files (filename, extracted_text, uploaded, file_type, mime_type, image_base64, category_id)
                 VALUES (?, ?, ?, 'image', ?, ?, ?)""",
              (filename, "[Image file]", now, mime_type, image_base64, category_id))
    file_id = c.lastrowid
    conn.commit(); conn.close()
    return file_id


def get_all_files():
    conn = get_db()
    rows = conn.execute("SELECT id, filename, uploaded, file_type, category_id FROM files ORDER BY uploaded DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_file_text(file_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def rename_file(file_id, filename):
    conn = get_db()
    conn.execute("UPDATE files SET filename = ? WHERE id = ?", (filename, file_id))
    conn.commit(); conn.close()


def set_file_category(file_id, category_id):
    conn = get_db()
    conn.execute("UPDATE files SET category_id = ? WHERE id = ?", (category_id, file_id))
    conn.commit(); conn.close()


def delete_file(file_id):
    conn = get_db()
    conn.execute("DELETE FROM file_chunks WHERE file_id = ?", (file_id,))
    conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
    conn.commit(); conn.close()


def search_file_chunks(query, top_n=4):
    words = set(w.lower().strip(".,!?;:") for w in query.split() if len(w) > 2)
    if not words:
        return []
    categories = {c["id"]: c["name"].lower() for c in get_file_categories()}
    query_lower = query.lower()
    conn = get_db()
    rows = conn.execute("""SELECT fc.chunk_text, f.filename, f.category_id
                           FROM file_chunks fc JOIN files f ON fc.file_id = f.id""").fetchall()
    conn.close()
    scored = []
    for r in rows:
        chunk_lower = r["chunk_text"].lower()
        score = sum(1 for w in words if w in chunk_lower)
        if r["category_id"] and categories.get(r["category_id"], "") in query_lower:
            score += 5
        if score > 0:
            scored.append((score, r["filename"], r["chunk_text"]))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:top_n]


# ── FILE CATEGORIES ──
def create_file_category(name):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    max_row = c.execute("SELECT COALESCE(MAX(order_index), -1) as m FROM file_categories").fetchone()
    c.execute("INSERT INTO file_categories (name, created, order_index) VALUES (?, ?, ?)",
              (name, now, max_row["m"] + 1))
    cat_id = c.lastrowid
    conn.commit(); conn.close()
    return cat_id


def get_file_categories():
    conn = get_db()
    rows = conn.execute("SELECT * FROM file_categories ORDER BY order_index ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def rename_file_category(cat_id, name):
    conn = get_db()
    conn.execute("UPDATE file_categories SET name = ? WHERE id = ?", (name, cat_id))
    conn.commit(); conn.close()


def delete_file_category(cat_id):
    conn = get_db()
    conn.execute("UPDATE files SET category_id = NULL WHERE category_id = ?", (cat_id,))
    conn.execute("DELETE FROM file_categories WHERE id = ?", (cat_id,))
    conn.commit(); conn.close()


# ── PROJECTS (chat folders) ──
def create_project(name):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    max_row = c.execute("SELECT COALESCE(MAX(order_index), -1) as m FROM projects").fetchone()
    c.execute("INSERT INTO projects (name, created, order_index) VALUES (?, ?, ?)",
              (name, now, max_row["m"] + 1))
    project_id = c.lastrowid
    conn.commit(); conn.close()
    return project_id


def get_all_projects():
    conn = get_db()
    rows = conn.execute("SELECT * FROM projects ORDER BY order_index ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_project(project_id):
    conn = get_db()
    conn.execute("UPDATE conversations SET project_id = NULL WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    conn.commit(); conn.close()


def swap_project_order(id_a, id_b):
    conn = get_db()
    row_a = conn.execute("SELECT order_index FROM projects WHERE id = ?", (id_a,)).fetchone()
    row_b = conn.execute("SELECT order_index FROM projects WHERE id = ?", (id_b,)).fetchone()
    if row_a and row_b:
        conn.execute("UPDATE projects SET order_index = ? WHERE id = ?", (row_b["order_index"], id_a))
        conn.execute("UPDATE projects SET order_index = ? WHERE id = ?", (row_a["order_index"], id_b))
        conn.commit()
    conn.close()


# ── SETTINGS ──
def get_setting(key, default=None):
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else default


def set_setting(key, value):
    conn = get_db()
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (key, value))
    conn.commit(); conn.close()


# ── USAGE LOG ──
def log_usage(input_tokens, output_tokens):
    now = datetime.utcnow().isoformat()
    conn = get_db()
    conn.execute("INSERT INTO usage_log (input_tokens, output_tokens, created) VALUES (?, ?, ?)",
                 (input_tokens, output_tokens, now))
    conn.commit(); conn.close()


def get_usage_summary():
    conn = get_db()
    row = conn.execute("""SELECT COALESCE(SUM(input_tokens),0) as in_tok, COALESCE(SUM(output_tokens),0) as out_tok
                           FROM usage_log WHERE created >= datetime('now','-30 days')""").fetchone()
    conn.close()
    return {"input_tokens": row["in_tok"], "output_tokens": row["out_tok"]}


# ── PROJECT X — CLASSES ──
def px_create_class(name):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    max_row = c.execute("SELECT COALESCE(MAX(order_index), -1) as m FROM px_classes").fetchone()
    c.execute("INSERT INTO px_classes (name, created, order_index) VALUES (?, ?, ?)",
              (name, now, max_row["m"] + 1))
    class_id = c.lastrowid
    conn.commit(); conn.close()
    return class_id


def px_get_classes():
    conn = get_db()
    rows = conn.execute("SELECT * FROM px_classes ORDER BY order_index ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def px_delete_class(class_id):
    conn = get_db()
    conn.execute("""DELETE FROM px_categories WHERE class_id = ?""", (class_id,))
    conn.execute("DELETE FROM px_assignments WHERE class_id = ?", (class_id,))
    conn.execute("DELETE FROM px_classes WHERE id = ?", (class_id,))
    conn.commit(); conn.close()


# ── PROJECT X — CATEGORIES (5.6) ──
def px_create_category(class_id, name, weight_percent=0):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    max_row = c.execute("SELECT COALESCE(MAX(order_index), -1) as m FROM px_categories WHERE class_id = ?", (class_id,)).fetchone()
    c.execute("INSERT INTO px_categories (class_id, name, weight_percent, created, order_index) VALUES (?, ?, ?, ?, ?)",
              (class_id, name, weight_percent, now, max_row["m"] + 1))
    cat_id = c.lastrowid
    conn.commit(); conn.close()
    return cat_id


def px_get_categories(class_id):
    conn = get_db()
    rows = conn.execute("SELECT * FROM px_categories WHERE class_id = ? ORDER BY order_index ASC", (class_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def px_update_category(cat_id, name=None, weight_percent=None):
    conn = get_db()
    existing = conn.execute("SELECT * FROM px_categories WHERE id = ?", (cat_id,)).fetchone()
    if not existing:
        conn.close(); return
    new_name = name if name is not None else existing["name"]
    new_weight = weight_percent if weight_percent is not None else existing["weight_percent"]
    conn.execute("UPDATE px_categories SET name = ?, weight_percent = ? WHERE id = ?", (new_name, new_weight, cat_id))
    conn.commit(); conn.close()


def px_delete_category(cat_id):
    conn = get_db()
    conn.execute("UPDATE px_assignments SET category_id = NULL WHERE category_id = ?", (cat_id,))
    conn.execute("DELETE FROM px_categories WHERE id = ?", (cat_id,))
    conn.commit(); conn.close()


# ── PROJECT X — ASSIGNMENTS ──
def px_create_assignment(class_id, data):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    c.execute("""INSERT INTO px_assignments
        (class_id, name, status, date_handed_out, date_due, date_completed, date_graded, level, grade, notes, created, category_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
        class_id, data.get("name", ""), data.get("status", "Not Started"),
        data.get("date_handed_out", ""), data.get("date_due", ""),
        data.get("date_completed", ""), data.get("date_graded", ""),
        data.get("level", "Medium"), data.get("grade", ""), data.get("notes", ""), now,
        data.get("category_id")
    ))
    aid = c.lastrowid
    conn.commit(); conn.close()
    return aid


def px_get_assignments(class_id):
    conn = get_db()
    rows = conn.execute("SELECT * FROM px_assignments WHERE class_id = ? ORDER BY id ASC", (class_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def px_get_assignments_by_category(category_id):
    conn = get_db()
    rows = conn.execute("SELECT * FROM px_assignments WHERE category_id = ? ORDER BY id ASC", (category_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def px_get_assignments_by_status(status):
    conn = get_db()
    rows = conn.execute("""SELECT a.*, c.name as class_name FROM px_assignments a
                           JOIN px_classes c ON a.class_id = c.id WHERE a.status = ?
                           ORDER BY a.date_due ASC""", (status,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def px_get_overdue_ungraded():
    cutoff = (date.today() - timedelta(days=7)).isoformat()
    conn = get_db()
    rows = conn.execute("""SELECT a.*, c.name as class_name FROM px_assignments a
                           JOIN px_classes c ON a.class_id = c.id
                           WHERE a.status NOT IN ('Graded','Completed')
                           AND a.date_due IS NOT NULL AND a.date_due != '' AND a.date_due < ?
                           ORDER BY a.date_due ASC""", (cutoff,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def px_update_assignment(assignment_id, data):
    conn = get_db()
    existing = conn.execute("SELECT * FROM px_assignments WHERE id = ?", (assignment_id,)).fetchone()
    if not existing:
        conn.close(); return
    merged = {**dict(existing), **data}
    conn.execute("""UPDATE px_assignments SET
        name=?, status=?, date_handed_out=?, date_due=?, date_completed=?, date_graded=?, level=?, grade=?, notes=?, category_id=?
        WHERE id=?""", (
        merged.get("name", ""), merged.get("status", "Not Started"),
        merged.get("date_handed_out", ""), merged.get("date_due", ""),
        merged.get("date_completed", ""), merged.get("date_graded", ""),
        merged.get("level", "Medium"), merged.get("grade", ""), merged.get("notes", ""),
        merged.get("category_id"), assignment_id
    ))
    conn.commit(); conn.close()


def px_delete_assignment(assignment_id):
    conn = get_db()
    conn.execute("DELETE FROM px_assignments WHERE id = ?", (assignment_id,))
    conn.commit(); conn.close()


def build_assignments_prompt():
    conn = get_db()
    rows = conn.execute("""SELECT a.name, a.date_due, a.status, c.name as class_name
                           FROM px_assignments a JOIN px_classes c ON a.class_id = c.id
                           WHERE a.status NOT IN ('Completed', 'Graded')
                           ORDER BY a.date_due ASC""").fetchall()
    conn.close()
    if not rows:
        return ""
    lines = "\n".join(f"- {r['name']} ({r['class_name']}) — due {r['date_due'] or 'no date set'}, status: {r['status']}"
                       for r in rows)
    return f"\n\nUPCOMING ASSIGNMENTS (Project X):\n{lines}"


def build_gradebook_prompt():
    """NEW (5.6): full gradebook (all classes, all assignments, with grades) for the chatbot-access toggle."""
    conn = get_db()
    rows = conn.execute("""SELECT a.name, a.status, a.grade, a.date_due, a.date_graded, c.name as class_name
                           FROM px_assignments a JOIN px_classes c ON a.class_id = c.id
                           ORDER BY c.name, a.date_due ASC""").fetchall()
    conn.close()
    if not rows:
        return ""
    lines = "\n".join(
        f"- [{r['class_name']}] {r['name']} — status: {r['status']}, grade: {r['grade'] or 'not graded'}"
        for r in rows
    )
    return f"\n\nFULL GRADEBOOK (Project X — every class, every assignment):\n{lines}"


# ── LINKS ──
def create_link(url, description):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    c.execute("INSERT INTO links (url, description, created) VALUES (?, ?, ?)", (url, description, now))
    link_id = c.lastrowid
    conn.commit(); conn.close()
    return link_id


def get_all_links():
    conn = get_db()
    rows = conn.execute("SELECT * FROM links ORDER BY created DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_link(link_id, url, description):
    conn = get_db()
    conn.execute("UPDATE links SET url = ?, description = ? WHERE id = ?", (url, description, link_id))
    conn.commit(); conn.close()


def delete_link(link_id):
    conn = get_db()
    conn.execute("DELETE FROM links WHERE id = ?", (link_id,))
    conn.commit(); conn.close()


# ── NEW (5.6): EXAM COUNTDOWN ──
def create_exam(name, exam_date):
    conn = get_db(); c = conn.cursor()
    count = c.execute("SELECT COUNT(*) as n FROM exams").fetchone()["n"]
    if count >= 10:
        conn.close()
        return None
    now = datetime.utcnow().isoformat()
    c.execute("INSERT INTO exams (name, exam_date, created) VALUES (?, ?, ?)", (name, exam_date, now))
    eid = c.lastrowid
    conn.commit(); conn.close()
    return eid


def get_exams():
    conn = get_db()
    rows = conn.execute("SELECT * FROM exams ORDER BY exam_date ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_exam(exam_id):
    conn = get_db()
    conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    conn.commit(); conn.close()


# ── NEW (5.6): SCHEDULE ──
def save_schedule_file(filename, file_base64, mime_type):
    now = datetime.utcnow().isoformat()
    conn = get_db(); c = conn.cursor()
    c.execute("INSERT INTO schedule_files (filename, mime_type, file_base64, uploaded) VALUES (?, ?, ?, ?)",
              (filename, mime_type, file_base64, now))
    fid = c.lastrowid
    conn.commit(); conn.close()
    return fid


def get_schedule_files():
    conn = get_db()
    rows = conn.execute("SELECT id, filename, mime_type, uploaded FROM schedule_files ORDER BY uploaded DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_schedule_file(file_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM schedule_files WHERE id = ?", (file_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_schedule_file(file_id):
    conn = get_db()
    conn.execute("DELETE FROM schedule_files WHERE id = ?", (file_id,))
    conn.commit(); conn.close()


# ── NEW (5.6): DAILY BRIEF CACHE ──
def get_daily_brief():
    conn = get_db()
    row = conn.execute("SELECT * FROM daily_brief WHERE id = 1").fetchone()
    conn.close()
    return dict(row) if row else None


def set_daily_brief(brief_date, content):
    conn = get_db()
    conn.execute("""INSERT INTO daily_brief (id, brief_date, content) VALUES (1, ?, ?)
                     ON CONFLICT(id) DO UPDATE SET brief_date = excluded.brief_date, content = excluded.content""",
                 (brief_date, content))
    conn.commit(); conn.close()