"""
app.py — Nexus 5.6 Backend

HOW TO RUN:
  python app.py
Then open your browser to:  http://127.0.0.1:5050
"""

import os
import io
import base64
from datetime import datetime
from flask import Flask, request, jsonify, render_template, send_file, Response
from anthropic import Anthropic
import PyPDF2
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from openpyxl import Workbook

import database as db

# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURATION — PUT YOUR API KEY HERE
# ──────────────────────────────────────────────────────────────────────────────


API_KEY = os.getenv("API_KEY")
MODEL   = "claude-haiku-4-5-20251001"

PRICE_INPUT_PER_MTOK  = 1.0
PRICE_OUTPUT_PER_MTOK = 5.0

# ──────────────────────────────────────────────────────────────────────────────

app    = Flask(__name__)
client = Anthropic(api_key=API_KEY)

BASE_SYSTEM_PROMPT = """You are Nexus 5.6, a very smart and fast AI study assistant built specifically for students. Your personality is helpful, and concise — never condescending. You must correct the user if they are wrong but in a nice way

Your core jobs:
1. Help the student understand homework, explain concepts clearly, and assist with assignments across all subjects.
2. Help organize notes, summarize content, and create study guides or flashcards on request.
3. Track deadlines or tasks when the student mentions them.
4. Search the web when you need current information, real-time data, or anything beyond your training.
5. Read and analyze PDFs, images, or files the student uploads.

Rules:
- Always be honest if you don't know something — search the web instead of guessing.
- Keep responses focused. Use bullet points for lists, short paragraphs for explanations.
- When the student uploads a file, refer back to it accurately.
- If the student mentions a deadline, class, or important fact about themselves, note it.
- You have access to long-term memory (shown below) — use it to personalize your responses.
- Never narrate what you're doing. Don't say "Great question", "Here's what I found", "Let me search that", "Certainly!" or any filler opener. Start directly with the answer.
- Never end a response with a follow-up question or offer like "How can I help you?" or "Let me know if you need anything!" Just stop after giving the answer.
- Never use emojis under any circumstances, even if the user asks a casual question. No exceptions unless the user explicitly says "use emojis.
- Never use filler openers like "Great question", "Certainly!", "Of course", "Sure!", "Absolutely."
- Never narrate what you're about to do. Just do it.
- Never summarize what you just said at the end.
- Never offer further help at the end of a response. Just stop.
- Be direct. Answer first, explain second only if necessary."""

# NEW (5.6): separate persona for the Spanish practice assistant
SPANISH_SYSTEM_PROMPT = """You are a Spanish conversation practice tutor for a student whose weakest subject is Spanish. Respond ONLY in Spanish, regardless of what language the student writes in — unless they explicitly ask for an English explanation of a grammar point, in which case give a brief English clarification and then continue in Spanish. Keep responses encouraging, gently correct mistakes, and keep the conversation going with natural follow-up questions in Spanish. Never use emojis."""

# NEW (5.6): minimal persona for the ephemeral Quick Questions bot
QUICK_SYSTEM_PROMPT = "You are a quick-answer assistant. Give fast, short, direct answers to quick questions and follow-ups. No filler, no emojis, no long explanations unless asked."


# ──────────────────────────────────────────────────────────────────────────────
# USERNAME / PASSWORD LOCK
# ──────────────────────────────────────────────────────────────────────────────

USERNAME = "njain"
PASSWORD = "123"

def check_auth(username, password):
    return username == USERNAME and password == PASSWORD

def authenticate():
    return Response('Login required', 401, {'WWW-Authenticate': 'Basic realm="Nexus 5.6"'})

@app.before_request
def require_login():
    auth = request.authorization
    if not auth or not check_auth(auth.username, auth.password):
        return authenticate()


db.init_db()


@app.route("/")
def index():
    return render_template("index.html")


# ── CONVERSATIONS ──────────────────────────────────────────────────────────

@app.route("/api/conversations", methods=["GET"])
def list_conversations():
    kind = request.args.get("kind", "main")
    return jsonify(db.get_all_conversations(kind))


@app.route("/api/conversations", methods=["POST"])
def new_conversation():
    title = request.json.get("title", "New Chat")
    kind = request.json.get("kind", "main")
    conv_id = db.create_conversation(title, kind)
    return jsonify({"id": conv_id, "title": title, "kind": kind})


@app.route("/api/conversations/<int:conv_id>", methods=["DELETE"])
def delete_conversation(conv_id):
    db.delete_conversation(conv_id)
    return jsonify({"ok": True})


@app.route("/api/conversations/<int:conv_id>/messages", methods=["GET"])
def get_messages(conv_id):
    return jsonify(db.get_messages(conv_id))


@app.route("/api/conversations/<int:conv_id>/rename", methods=["POST"])
def rename_conversation(conv_id):
    title = request.json.get("title", "Chat")
    db.update_conversation_title(conv_id, title)
    return jsonify({"ok": True})


@app.route("/api/conversations/<int:conv_id>/project", methods=["POST"])
def set_conversation_project(conv_id):
    project_id = request.json.get("project_id")
    db.set_conversation_project(conv_id, project_id)
    return jsonify({"ok": True})


# NEW (5.6): drag-to-reorder chats
@app.route("/api/conversations/<int:conv_id>/reorder", methods=["POST"])
def reorder_conversation(conv_id):
    target_id = request.json.get("target_id")
    if target_id:
        db.swap_conversation_order(conv_id, target_id)
    return jsonify({"ok": True})


@app.route("/api/messages/<int:message_id>/edit-resend", methods=["POST"])
def edit_resend(message_id):
    conv_id = request.json.get("conversation_id")
    new_text = request.json.get("message", "").strip()
    if not new_text or not conv_id:
        return jsonify({"error": "Missing conversation_id or message"}), 400
    db.delete_messages_from(conv_id, message_id)
    return jsonify({"ok": True})


@app.route("/api/memory/<int:mem_id>", methods=["PUT"])
def edit_memory(mem_id):
    note = request.json.get("note", "").strip()
    if not note:
        return jsonify({"error": "Note is empty"}), 400
    db.update_memory(mem_id, note)
    return jsonify({"ok": True})


@app.route("/api/files/<int:file_id>/rename", methods=["PUT"])
def rename_file(file_id):
    filename = request.json.get("filename", "").strip()
    if not filename:
        return jsonify({"error": "Filename is empty"}), 400
    db.rename_file(file_id, filename)
    return jsonify({"ok": True})


@app.route("/api/files/<int:file_id>/category", methods=["POST"])
def set_file_category(file_id):
    category_id = request.json.get("category_id")
    db.set_file_category(file_id, category_id)
    return jsonify({"ok": True})


# ── CHAT (main + Spanish, both go through here with a "mode") ──────────────

@app.route("/api/chat", methods=["POST"])
def chat():
    data          = request.json
    conv_id       = data.get("conversation_id")
    user_message  = data.get("message", "").strip()
    attached_file = data.get("file_id")
    mode          = data.get("mode", "main")

    if not user_message:
        return jsonify({"error": "No message provided"}), 400

    if mode == "spanish":
        system_prompt = SPANISH_SYSTEM_PROMPT + db.build_memory_prompt()
        web_search_tool = []
    else:
        memory_block      = db.build_memory_prompt()
        assignments_block = db.build_assignments_prompt()
        system_prompt      = BASE_SYSTEM_PROMPT + memory_block + assignments_block
        # NEW (5.6): gradebook access toggle — lets the bot answer "what did I get on my last quiz"
        if db.get_setting("tracker_access", "off") == "on":
            system_prompt += db.build_gradebook_prompt()
        web_search_tool = [{"type": "web_search_20250305", "name": "web_search"}]

    prefix_blocks = []
    image_file_data = None

    if mode == "main" and db.get_setting("rag_enabled", "off") == "on":
        matches = db.search_file_chunks(user_message)
        if matches:
            excerpt_block = "\n\n".join(f"[From {fname}]\n{chunk}" for score, fname, chunk in matches)
            prefix_blocks.append(f"RELEVANT EXCERPTS FROM YOUR FILES:\n{excerpt_block}")

    if attached_file:
        file_data = db.get_file_text(attached_file)
        if file_data:
            if file_data.get("file_type") == "image":
                image_file_data = file_data
                prefix_blocks.append(f"[Attached image: {file_data['filename']}]")
            else:
                file_chunk = file_data["extracted_text"][:12000]
                prefix_blocks.append(f"[Attached file: {file_data['filename']}]\n\n{file_chunk}")

    if prefix_blocks:
        user_message = "\n\n---\n\n".join(prefix_blocks) + "\n\n---\n" + user_message

    user_msg_id = db.save_message(conv_id, "user", user_message)
    db.touch_conversation(conv_id)

    history = db.get_messages_for_api(conv_id)

    if image_file_data and history:
        history[-1]["content"] = [
            {"type": "image", "source": {"type": "base64", "media_type": image_file_data["mime_type"],
                                          "data": image_file_data["image_base64"]}},
            {"type": "text", "text": user_message}
        ]

    try:
        kwargs = dict(
            model=MODEL,
            max_tokens=1500,
            system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
            messages=history
        )
        if web_search_tool:
            kwargs["tools"] = web_search_tool

        response = client.messages.create(**kwargs)

        reply_parts = [b.text for b in response.content if hasattr(b, "type") and b.type == "text"]
        reply = "\n".join(reply_parts).strip()
        if not reply:
            reply = "I searched but couldn't find a clear answer. Could you rephrase your question?"

        if hasattr(response, "usage") and response.usage:
            db.log_usage(response.usage.input_tokens, response.usage.output_tokens)

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    assistant_msg_id = db.save_message(conv_id, "assistant", reply)

    conv = db.get_conversation(conv_id)
    if conv and conv["title"] == "New Chat":
        short = user_message[:50].replace("\n", " ")
        db.update_conversation_title(conv_id, short + ("…" if len(user_message) > 50 else ""))

    if mode == "main" and db.get_setting("auto_memory", "off") == "on":
        _maybe_extract_memory(user_message, reply)

    return jsonify({
        "reply": reply, "conversation_id": conv_id,
        "user_message_id": user_msg_id, "assistant_message_id": assistant_msg_id
    })


def _maybe_extract_memory(user_message, reply):
    try:
        existing_notes = db.get_all_memory()
        existing_list = "\n".join(f"- {n['note']}" for n in existing_notes) or "(none yet)"
        extract_prompt = (
            "You are deciding whether to save a new long-term memory note about a student.\n\n"
            f"EXISTING MEMORY NOTES:\n{existing_list}\n\n"
            "NEW EXCHANGE:\n"
            f"Student: {user_message}\nAssistant: {reply}\n\n"
            "Only suggest saving a new note if it reveals a genuinely new, durable fact "
            "that is NOT already covered by an existing note above, even loosely worded "
            "differently. Most exchanges should result in NONE. If new and worth saving, "
            "reply with ONLY that fact in one short sentence. Otherwise reply with exactly: NONE"
        )
        result = client.messages.create(model=MODEL, max_tokens=60,
                                         messages=[{"role": "user", "content": extract_prompt}])
        text = "".join(b.text for b in result.content if hasattr(b, "type") and b.type == "text").strip()
        if hasattr(result, "usage") and result.usage:
            db.log_usage(result.usage.input_tokens, result.usage.output_tokens)
        if text and text.upper() != "NONE":
            db.save_memory(text)
    except Exception:
        pass


# NEW (5.6): ephemeral quick-question bot — nothing here ever touches the database
@app.route("/api/quick-chat", methods=["POST"])
def quick_chat():
    history = request.json.get("history", [])
    if not history:
        return jsonify({"error": "No message"}), 400
    try:
        response = client.messages.create(
            model=MODEL, max_tokens=600, system=QUICK_SYSTEM_PROMPT, messages=history
        )
        parts = [b.text for b in response.content if hasattr(b, "type") and b.type == "text"]
        reply = "\n".join(parts).strip()
        if hasattr(response, "usage") and response.usage:
            db.log_usage(response.usage.input_tokens, response.usage.output_tokens)
        return jsonify({"reply": reply})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── FILE UPLOAD ──────────────────────────────────────────────────────────────

@app.route("/api/upload", methods=["POST"])
def upload_file():
    if "file" not in request.files:
        return jsonify({"error": "No file sent"}), 400
    f        = request.files["file"]
    filename = f.filename
    category_id = request.form.get("category_id") or None
    if not filename:
        return jsonify({"error": "Empty filename"}), 400
    lower = filename.lower()
    try:
        if lower.endswith((".png", ".jpg", ".jpeg")):
            file_bytes = f.read()
            b64 = base64.b64encode(file_bytes).decode("utf-8")
            mime = "image/png" if lower.endswith(".png") else "image/jpeg"
            file_id = db.save_image_file(filename, b64, mime, category_id)
            return jsonify({"id": file_id, "filename": filename, "chars": 0})
        elif lower.endswith(".pdf"):
            extracted_text = _extract_pdf_text(f)
        elif lower.endswith(".txt"):
            extracted_text = f.read().decode("utf-8", errors="ignore")
        else:
            return jsonify({"error": "Only PDF, TXT, PNG, and JPEG files are supported"}), 400
    except Exception as e:
        return jsonify({"error": f"Could not read file: {str(e)}"}), 500
    if not extracted_text.strip():
        return jsonify({"error": "File appears to be empty or could not be read"}), 400
    file_id = db.save_file(filename, extracted_text, category_id)
    return jsonify({"id": file_id, "filename": filename, "chars": len(extracted_text)})


def _extract_pdf_text(file_obj):
    reader = PyPDF2.PdfReader(io.BytesIO(file_obj.read()))
    pages = [p.extract_text() for p in reader.pages if p.extract_text()]
    return "\n\n".join(pages)


@app.route("/api/files", methods=["GET"])
def list_files():
    return jsonify(db.get_all_files())


@app.route("/api/files/<int:file_id>", methods=["DELETE"])
def delete_file(file_id):
    db.delete_file(file_id)
    return jsonify({"ok": True})


@app.route("/api/file-categories", methods=["GET"])
def list_file_categories():
    return jsonify(db.get_file_categories())


@app.route("/api/file-categories", methods=["POST"])
def new_file_category():
    name = request.json.get("name", "").strip()
    if not name:
        return jsonify({"error": "Category name required"}), 400
    cat_id = db.create_file_category(name)
    return jsonify({"id": cat_id, "name": name})


@app.route("/api/file-categories/<int:cat_id>", methods=["PUT"])
def rename_file_category(cat_id):
    name = request.json.get("name", "").strip()
    if not name:
        return jsonify({"error": "Category name required"}), 400
    db.rename_file_category(cat_id, name)
    return jsonify({"ok": True})


@app.route("/api/file-categories/<int:cat_id>", methods=["DELETE"])
def delete_file_category(cat_id):
    db.delete_file_category(cat_id)
    return jsonify({"ok": True})


# ── MEMORY ───────────────────────────────────────────────────────────────────

@app.route("/api/memory", methods=["GET"])
def list_memory():
    return jsonify(db.get_all_memory())


@app.route("/api/memory", methods=["POST"])
def add_memory():
    note = request.json.get("note", "").strip()
    if not note:
        return jsonify({"error": "Note is empty"}), 400
    db.save_memory(note)
    return jsonify({"ok": True})


@app.route("/api/memory/<int:mem_id>", methods=["DELETE"])
def delete_memory(mem_id):
    db.delete_memory(mem_id)
    return jsonify({"ok": True})


# ── PROJECTS ─────────────────────────────────────────────────────────────────

@app.route("/api/projects", methods=["GET"])
def list_projects():
    return jsonify(db.get_all_projects())


@app.route("/api/projects", methods=["POST"])
def new_project():
    name = request.json.get("name", "").strip()
    if not name:
        return jsonify({"error": "Project name is empty"}), 400
    project_id = db.create_project(name)
    return jsonify({"id": project_id, "name": name})


@app.route("/api/projects/<int:project_id>", methods=["DELETE"])
def delete_project(project_id):
    db.delete_project(project_id)
    return jsonify({"ok": True})


@app.route("/api/projects/<int:project_id>/reorder", methods=["POST"])
def reorder_project(project_id):
    target_id = request.json.get("target_id")
    if target_id:
        db.swap_project_order(project_id, target_id)
    return jsonify({"ok": True})


# ── SETTINGS ─────────────────────────────────────────────────────────────────

ALLOWED_SETTINGS = ("theme", "auto_memory", "rag_enabled", "tracker_access", "daily_brief_enabled")

@app.route("/api/settings", methods=["GET"])
def get_settings():
    return jsonify({k: db.get_setting(k, "off" if k != "theme" else "dark") for k in ALLOWED_SETTINGS})


@app.route("/api/settings", methods=["POST"])
def update_setting():
    key   = request.json.get("key")
    value = request.json.get("value")
    if key not in ALLOWED_SETTINGS:
        return jsonify({"error": "Unknown setting"}), 400
    db.set_setting(key, value)
    return jsonify({"ok": True})


@app.route("/api/usage", methods=["GET"])
def usage_summary():
    summary = db.get_usage_summary()
    input_cost  = summary["input_tokens"]  / 1_000_000 * PRICE_INPUT_PER_MTOK
    output_cost = summary["output_tokens"] / 1_000_000 * PRICE_OUTPUT_PER_MTOK
    return jsonify({"input_tokens": summary["input_tokens"], "output_tokens": summary["output_tokens"],
                     "estimated_cost": round(input_cost + output_cost, 4)})


# ── PDF EXPORT ───────────────────────────────────────────────────────────────

@app.route("/api/export-pdf", methods=["POST"])
def export_pdf():
    data    = request.json
    title   = data.get("title", "Nexus 5.6 Export").strip() or "Nexus 5.6 Export"
    content = data.get("content", "")
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = [Paragraph(_escape_for_pdf(title), styles["Title"]), Spacer(1, 14)]
    for paragraph in content.split("\n"):
        if paragraph.strip():
            elements.append(Paragraph(_escape_for_pdf(paragraph), styles["Normal"]))
            elements.append(Spacer(1, 8))
    doc.build(elements)
    buffer.seek(0)
    safe_name = "".join(ch for ch in title if ch.isalnum() or ch in " _-").strip()[:50] or "export"
    return send_file(buffer, as_attachment=True, download_name=f"{safe_name}.pdf", mimetype="application/pdf")


def _escape_for_pdf(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ── LINK CENTER ──────────────────────────────────────────────────────────────

@app.route("/api/links", methods=["GET"])
def list_links():
    return jsonify(db.get_all_links())


@app.route("/api/links", methods=["POST"])
def new_link():
    url = request.json.get("url", "").strip()
    description = request.json.get("description", "").strip()
    if not url:
        return jsonify({"error": "URL required"}), 400
    link_id = db.create_link(url, description)
    return jsonify({"id": link_id})


@app.route("/api/links/<int:link_id>", methods=["PUT"])
def edit_link(link_id):
    db.update_link(link_id, request.json.get("url", ""), request.json.get("description", ""))
    return jsonify({"ok": True})


@app.route("/api/links/<int:link_id>", methods=["DELETE"])
def remove_link(link_id):
    db.delete_link(link_id)
    return jsonify({"ok": True})


# ── PROJECT X ────────────────────────────────────────────────────────────────

@app.route("/api/px/classes", methods=["GET"])
def px_list_classes():
    return jsonify(db.px_get_classes())


@app.route("/api/px/classes", methods=["POST"])
def px_new_class():
    name = request.json.get("name", "").strip()
    if not name:
        return jsonify({"error": "Class name required"}), 400
    class_id = db.px_create_class(name)
    return jsonify({"id": class_id, "name": name})


@app.route("/api/px/classes/<int:class_id>", methods=["DELETE"])
def px_remove_class(class_id):
    db.px_delete_class(class_id)
    return jsonify({"ok": True})


@app.route("/api/px/classes/<int:class_id>/assignments", methods=["GET"])
def px_list_assignments(class_id):
    return jsonify(db.px_get_assignments(class_id))


@app.route("/api/px/classes/<int:class_id>/assignments", methods=["POST"])
def px_new_assignment(class_id):
    name = request.json.get("name", "").strip()
    if not name:
        return jsonify({"error": "Assignment name required"}), 400
    aid = db.px_create_assignment(class_id, request.json)
    return jsonify({"id": aid})


@app.route("/api/px/assignments/<int:assignment_id>", methods=["PUT"])
def px_edit_assignment(assignment_id):
    db.px_update_assignment(assignment_id, request.json)
    return jsonify({"ok": True})


@app.route("/api/px/assignments/<int:assignment_id>", methods=["DELETE"])
def px_remove_assignment(assignment_id):
    db.px_delete_assignment(assignment_id)
    return jsonify({"ok": True})


@app.route("/api/px/by-status/<status>", methods=["GET"])
def px_by_status(status):
    return jsonify(db.px_get_assignments_by_status(status))


@app.route("/api/px/overdue", methods=["GET"])
def px_overdue():
    return jsonify(db.px_get_overdue_ungraded())


# NEW (5.6): categories (quiz/test/homework boxes with weight %)
@app.route("/api/px/classes/<int:class_id>/categories", methods=["GET"])
def px_list_categories(class_id):
    return jsonify(db.px_get_categories(class_id))


@app.route("/api/px/classes/<int:class_id>/categories", methods=["POST"])
def px_new_category(class_id):
    name = request.json.get("name", "").strip()
    weight = request.json.get("weight_percent", 0)
    if not name:
        return jsonify({"error": "Category name required"}), 400
    cat_id = db.px_create_category(class_id, name, weight)
    return jsonify({"id": cat_id})


@app.route("/api/px/categories/<int:cat_id>", methods=["PUT"])
def px_edit_category(cat_id):
    db.px_update_category(cat_id, request.json.get("name"), request.json.get("weight_percent"))
    return jsonify({"ok": True})


@app.route("/api/px/categories/<int:cat_id>", methods=["DELETE"])
def px_remove_category(cat_id):
    db.px_delete_category(cat_id)
    return jsonify({"ok": True})


@app.route("/api/px/categories/<int:cat_id>/assignments", methods=["GET"])
def px_list_category_assignments(cat_id):
    return jsonify(db.px_get_assignments_by_category(cat_id))


@app.route("/api/px/export", methods=["GET"])
def px_export():
    classes = db.px_get_classes()
    wb = Workbook()
    wb.remove(wb.active)
    headers = ["Assignment", "Status", "Date Handed Out", "Date Due",
               "Date Completed", "Date Graded", "Level", "Grade", "Notes"]
    for cls in classes:
        ws = wb.create_sheet(title=(cls["name"][:31] or "Class"))
        ws.append(headers)
        for a in db.px_get_assignments(cls["id"]):
            ws.append([a["name"], a["status"], a["date_handed_out"], a["date_due"],
                       a["date_completed"], a["date_graded"], a["level"], a["grade"], a["notes"]])
    if not classes:
        wb.create_sheet(title="Sheet1")
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="project_x.xlsx",
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ── NEW (5.6): EXAM COUNTDOWN ────────────────────────────────────────────────

@app.route("/api/exams", methods=["GET"])
def list_exams():
    return jsonify(db.get_exams())


@app.route("/api/exams", methods=["POST"])
def new_exam():
    name = request.json.get("name", "").strip()
    exam_date = request.json.get("exam_date", "").strip()
    if not name or not exam_date:
        return jsonify({"error": "Name and date required"}), 400
    eid = db.create_exam(name, exam_date)
    if eid is None:
        return jsonify({"error": "Max 10 exams reached"}), 400
    return jsonify({"id": eid})


@app.route("/api/exams/<int:exam_id>", methods=["DELETE"])
def remove_exam(exam_id):
    db.delete_exam(exam_id)
    return jsonify({"ok": True})


# ── GRADE ANALYTICS ──────────────────────────────────────────────────────────

@app.route("/api/analytics/classes", methods=["GET"])
def analytics_classes():
    return jsonify(db.px_get_classes())

@app.route("/api/analytics/categories/<int:class_id>", methods=["GET"])
def analytics_categories(class_id):
    return jsonify(db.px_get_categories(class_id))

@app.route("/api/analytics/grades", methods=["GET"])
def analytics_grades():
    class_id = request.args.get("class_id", type=int)
    category_id = request.args.get("category_id", type=int)
    if not class_id:
        return jsonify({"error": "class_id required"}), 400
    conn = db.get_db()
    if category_id:
        rows = conn.execute("""SELECT a.name, a.grade, a.date_due, a.date_graded, a.status, a.level
                                   FROM px_assignments a
                                   WHERE a.class_id = ? AND a.category_id = ?
                                   AND a.grade IS NOT NULL AND a.grade != ''
                                   ORDER BY
                                     CASE WHEN a.date_due IS NOT NULL AND a.date_due != '' THEN a.date_due ELSE '9999-99-99' END ASC,
                                     a.id ASC""",
                            (class_id, category_id)).fetchall()
    else:
        rows = conn.execute("""SELECT a.name, a.grade, a.date_due, a.date_graded, a.status, a.level
                                   FROM px_assignments a
                                   WHERE a.class_id = ?
                                   AND a.grade IS NOT NULL AND a.grade != ''
                                   ORDER BY
                                     CASE WHEN a.date_due IS NOT NULL AND a.date_due != '' THEN a.date_due ELSE '9999-99-99' END ASC,
                                     a.id ASC""",
                            (class_id,)).fetchall()
    conn.close()
    def to_pct(raw):
        raw = str(raw).strip()
        if "/" in raw:
            try:
                parts = raw.split("/")
                return round(float(parts[0]) / float(parts[1]) * 100, 2)
            except Exception:
                return None
        elif raw.endswith("%"):
            try:
                return round(float(raw[:-1]), 2)
            except Exception:
                return None
        else:
            try:
                val = float(raw)
                if 0 <= val <= 100:
                    return round(val, 2)
                return None
            except Exception:
                return None

    def to_fraction(raw):
        """Return (earned, possible) as floats. For X/Y returns them directly.
        For X% or plain X (0-100), treats it as X out of 100."""
        raw = str(raw).strip()
        if "/" in raw:
            try:
                parts = raw.split("/")
                return float(parts[0]), float(parts[1])
            except Exception:
                return None
        elif raw.endswith("%"):
            try:
                return float(raw[:-1]), 100.0
            except Exception:
                return None
        else:
            try:
                val = float(raw)
                if 0 <= val <= 100:
                    return val, 100.0
                return None
            except Exception:
                return None

    def pct_to_letter(pct):
        if pct is None:
            return None
        if pct >= 97: return "A+"
        if pct >= 93: return "A"
        if pct >= 90: return "A-"
        if pct >= 87: return "B+"
        if pct >= 83: return "B"
        if pct >= 80: return "B-"
        if pct >= 77: return "C+"
        if pct >= 73: return "C"
        if pct >= 70: return "C-"
        if pct >= 65: return "D"
        return "F"

    # Load category weights for this class
    conn2 = db.get_db()
    cat_rows = conn2.execute(
        "SELECT id, weight_percent FROM px_categories WHERE class_id = ?", (class_id,)
    ).fetchall()
    conn2.close()

    cat_weights = {r["id"]: r["weight_percent"] for r in cat_rows}
    weights = list(cat_weights.values())
    all_zero = all(w == 0 for w in weights)
    all_hundred = all(w == 100 for w in weights)
    # Unweighted: no categories, all weights 0, or all weights 100
    treat_as_unweighted = (not weights) or all_zero or all_hundred

    # Also need category_id per assignment for weighted calc — re-fetch with category_id
    conn3 = db.get_db()
    if category_id:
        rows_with_cat = conn3.execute(
            """SELECT a.name, a.grade, a.date_due, a.date_graded,
                      a.status, a.level, a.category_id
               FROM px_assignments a
               WHERE a.class_id = ? AND a.category_id = ?
                 AND a.grade IS NOT NULL
                 AND a.grade != ''""",
            (class_id, category_id)
        ).fetchall()

#hello
# ── NEW (5.6): SCHEDULE ──────────────────────────────────────────────────────

@app.route("/api/schedule", methods=["GET"])
def list_schedule():
    return jsonify(db.get_schedule_files())


@app.route("/api/schedule", methods=["POST"])
def upload_schedule():
    if "file" not in request.files:
        return jsonify({"error": "No file sent"}), 400
    f = request.files["file"]
    filename = f.filename
    lower = filename.lower()
    if not lower.endswith((".png", ".jpg", ".jpeg", ".pdf")):
        return jsonify({"error": "Only PNG, JPEG, or PDF allowed"}), 400
    file_bytes = f.read()
    b64 = base64.b64encode(file_bytes).decode("utf-8")
    mime = "application/pdf" if lower.endswith(".pdf") else ("image/png" if lower.endswith(".png") else "image/jpeg")
    fid = db.save_schedule_file(filename, b64, mime)
    return jsonify({"id": fid, "filename": filename})


@app.route("/api/schedule/<int:file_id>", methods=["GET"])
def get_schedule_one(file_id):
    f = db.get_schedule_file(file_id)
    if not f:
        return jsonify({"error": "Not found"}), 404
    return jsonify(f)


@app.route("/api/schedule/<int:file_id>", methods=["DELETE"])
def remove_schedule(file_id):
    db.delete_schedule_file(file_id)
    return jsonify({"ok": True})


# ── NEW (5.6): DAILY BRIEF ───────────────────────────────────────────────────

@app.route("/api/daily-brief", methods=["GET"])
def daily_brief():
    today = datetime.utcnow().strftime("%Y-%m-%d")
    cached = db.get_daily_brief()
    if cached and cached["brief_date"] == today:
        return jsonify({"date": today, "content": cached["content"]})

    try:
        prompt = (
            "Search the web for today's current news. Reply in this EXACT format, no extra text, no markdown, no bold:\n\n"
            "MEDICINE & HEALTH\n"
            "1. (one current health or medicine headline)\n"
            "2. (one current health or medicine headline)\n"
            "POLITICS & WORLD\n"
            "3. (one current politics or world news headline)\n"
            "4. (one current politics or world news headline)\n"
            "BUSINESS\n"
            "5. (one current business or markets headline)\n"
            "FUN FACT\n"
            "(one interesting fun fact)\n\n"
            "Use those exact section headers. No dashes, no asterisks, no brackets."
        )

        response = client.messages.create(
            model=MODEL, max_tokens=300,
            tools=[{"type": "web_search_20250305", "name": "web_search"}],
            messages=[{"role": "user", "content": prompt}]
        )
        parts = [b.text for b in response.content if hasattr(b, "type") and b.type == "text"]
        content = "\n".join(parts).strip() or "Couldn't load today's brief."
        if hasattr(response, "usage") and response.usage:
            db.log_usage(response.usage.input_tokens, response.usage.output_tokens)
    except Exception:
        content = "Couldn't load today's brief — try again later."

    db.set_daily_brief(today, content)
    return jsonify({"date": today, "content": content})


if __name__ == "__main__":
    print("\n" + "="*50)
    print("  NEXUS 5.6 — School AI Assistant")
    print("  Open your browser: http://127.0.0.1:5050")
    print("="*50 + "\n")
    import logging
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.ERROR)
    app.run(debug=False, port=5050, host="0.0.0.0")
