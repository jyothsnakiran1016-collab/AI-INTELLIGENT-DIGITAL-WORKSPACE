from datetime import datetime, date
from pathlib import Path
from collections import Counter
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask import Flask, flash, redirect, render_template, request, session, url_for
import sqlite3, re, os
import requests

app = Flask(__name__)
app.secret_key = os.environ.get("WORKSPACE_SECRET", "development-key-change-before-deployment")
BASE = Path(__file__).parent
DB = BASE / "workspace.db"
UPLOAD_DIR = BASE / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
ALLOWED = {"txt", "pdf"}
MAX_UPLOAD = 5 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD

def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db

def initialize():
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            title TEXT NOT NULL, category TEXT DEFAULT 'General', due_date TEXT,
            done INTEGER DEFAULT 0, created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS notes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            title TEXT NOT NULL, body TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS documents(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            filename TEXT NOT NULL, extracted_text TEXT NOT NULL, uploaded_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id))""")
initialize()
def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def smart_summary(text, count=3):
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if len(s.strip()) > 15]
    if not sentences:
        return "Please enter a few complete sentences."
    stop = set("the and for are was were with that this from have has had you your they their but not can will into its our about also which when what where been being a an of to in on is it as at by or be we he she".split())
    words = [w for w in re.findall(r"[a-z']+", text.lower()) if w not in stop and len(w) > 2]
    freq = Counter(words)
    scored = []
    for i, sentence in enumerate(sentences):
        ws = re.findall(r"[a-z']+", sentence.lower())
        score = sum(freq[w] for w in ws) / max(len(ws), 1)
        scored.append((score, i, sentence))
    chosen = sorted(sorted(scored, key=lambda x: (-x[0], x[1]))[:max(1, min(count, 8))], key=lambda x: x[1])
    return " ".join(x[2] for x in chosen)

def ai_summarize(text, count=3):
    if count == 2:
        instruction = "Summarize this document in exactly 2 short and simple lines."
    elif count == 3:
        instruction = "Give a medium-length summary with the main points."
    else:
        instruction = """Give a detailed summary with clear headings.
Explain every important point in simple English.
Include definitions, examples, and important details.
Do not skip key information."""

    prompt = instruction + "\n\nDocument:\n" + text[:12000]

    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3.2:3b",
                "prompt": prompt,
                "stream": False
            },
            timeout=180
        )
        response.raise_for_status()
        return response.json()["response"]

    except requests.exceptions.ConnectionError:
        return "Please start Ollama and try again."
    except requests.exceptions.Timeout:
        return "AI took too long. Please try again."
    except Exception as e:
        return "Summary error: " + str(e)


@app.route("/")
def landing():
    if "user_id" in session:
        return redirect(url_for("home"))
    return redirect(url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(username) < 3 or len(password) < 6:
            flash("Username must have 3+ characters and password 6+ characters.", "error")
        else:
            try:
                with connect() as db:
                    db.execute("INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)",
                               (username, generate_password_hash(password), datetime.now().isoformat(timespec="seconds")))
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That username is already taken.", "error")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with connect() as db:
            user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("home"))
        flash("Incorrect username or password.", "error")
    return render_template("auth.html", mode="login")

@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def home():
    uid = session["user_id"]
    with connect() as db:
        tasks = db.execute("SELECT * FROM tasks WHERE user_id=? ORDER BY done, CASE WHEN due_date='' THEN 1 ELSE 0 END, due_date, id DESC", (uid,)).fetchall()
        notes = db.execute("SELECT * FROM notes WHERE user_id=? ORDER BY id DESC", (uid,)).fetchall()
        docs = db.execute("SELECT id,filename,uploaded_at FROM documents WHERE user_id=? ORDER BY id DESC", (uid,)).fetchall()
    query = request.args.get("q", "").strip().lower()
    if query:
        tasks = [t for t in tasks if query in t["title"].lower() or query in (t["category"] or "").lower()]
        notes = [n for n in notes if query in n["title"].lower() or query in n["body"].lower()]
    return render_template("index.html", tasks=tasks, notes=notes, docs=docs,
        pending=sum(not t["done"] for t in tasks), completed=sum(t["done"] for t in tasks),
        username=session.get("username"), query=request.args.get("q", ""))

@app.post("/task/add")
@login_required
def add_task():
    title = request.form.get("title", "").strip()
    if title:
        with connect() as db:
            db.execute("INSERT INTO tasks(user_id,title,category,due_date,created_at) VALUES(?,?,?,?,?)",
                (session["user_id"], title, request.form.get("category","General").strip() or "General",
                 request.form.get("due_date",""), datetime.now().isoformat(timespec="seconds")))
        flash("Task added.", "success")
    else: flash("Enter a task title.", "error")
    return redirect(url_for("home"))

@app.post("/task/toggle/<int:task_id>")
@login_required
def toggle_task(task_id):
    with connect() as db:
        db.execute("UPDATE tasks SET done=1-done WHERE id=? AND user_id=?", (task_id,session["user_id"]))
    return redirect(url_for("home"))

@app.post("/task/delete/<int:task_id>")
@login_required
def delete_task(task_id):
    with connect() as db:
        db.execute("DELETE FROM tasks WHERE id=? AND user_id=?", (task_id,session["user_id"]))
    return redirect(url_for("home"))

@app.post("/note/add")
@login_required
def add_note():
    title, body = request.form.get("note_title","").strip(), request.form.get("note_body","").strip()
    if title and body:
        with connect() as db:
            db.execute("INSERT INTO notes(user_id,title,body,updated_at) VALUES(?,?,?,?)",
                       (session["user_id"],title,body,datetime.now().strftime("%Y-%m-%d %H:%M")))
        flash("Note saved.", "success")
    else: flash("Enter a note title and content.", "error")
    return redirect(url_for("home"))

@app.route("/note/edit/<int:note_id>", methods=["GET","POST"])
@login_required
def edit_note(note_id):
    with connect() as db:
        note = db.execute("SELECT * FROM notes WHERE id=? AND user_id=?", (note_id,session["user_id"])).fetchone()
        if not note: return redirect(url_for("home"))
        if request.method == "POST":
            title, body = request.form.get("title","").strip(), request.form.get("body","").strip()
            if title and body:
                db.execute("UPDATE notes SET title=?,body=?,updated_at=? WHERE id=? AND user_id=?",
                           (title,body,datetime.now().strftime("%Y-%m-%d %H:%M"),note_id,session["user_id"]))
                flash("Note updated.", "success")
                return redirect(url_for("home"))
            flash("Both title and content are required.", "error")
    return render_template("edit_note.html", note=note)

@app.post("/note/delete/<int:note_id>")
@login_required
def delete_note(note_id):
    with connect() as db:
        db.execute("DELETE FROM notes WHERE id=? AND user_id=?", (note_id,session["user_id"]))
    return redirect(url_for("home"))

@app.route("/summarizer", methods=["GET","POST"])
@login_required
def summarizer():
    summary, source_text = "", ""
    if request.method == "POST":
        source_text = request.form.get("source_text","").strip()
        try:
            count = int(request.form.get("sentence_count", "3"))
            count = max(1, min(count, 8))
        except ValueError:
            count = 3        
        if len(source_text) < 40: flash("Please enter at least 40 characters.", "error")
        else: summary = ai_summarize(source_text, count)
    return render_template("summarizer.html", summary=summary, source_text=source_text)

@app.route("/documents", methods=["GET","POST"])
@login_required
def documents():
    uid = session["user_id"]
    if request.method == "POST":
        f = request.files.get("document")
        if not f or not f.filename:
            flash("Choose a PDF or TXT file.", "error")
        else:
            safe = secure_filename(f.filename)
            ext = safe.rsplit(".",1)[-1].lower() if "." in safe else ""
            if ext not in ALLOWED:
                flash("Only PDF and TXT files are supported.", "error")
            else:
                data = f.read(MAX_UPLOAD + 1)
                if len(data) > MAX_UPLOAD:
                    flash("File is too large. Maximum size is 5 MB.", "error")
                else:
                    try:
                        if ext == "txt":
                            extracted = data.decode("utf-8-sig")
                        else:
                            from pypdf import PdfReader
                            import io
                            reader = PdfReader(io.BytesIO(data))
                            extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
                        if not extracted.strip(): raise ValueError("No readable text found.")
                        with connect() as db:
                            db.execute("INSERT INTO documents(user_id,filename,extracted_text,uploaded_at) VALUES(?,?,?,?)",
                                (uid,safe,extracted,datetime.now().strftime("%Y-%m-%d %H:%M")))
                        flash("Document uploaded and text extracted.", "success")
                    except Exception:
                        flash("Could not read this document. Try a text-based PDF or UTF-8 TXT file.", "error")
        return redirect(url_for("documents"))
    with connect() as db:
        docs = db.execute("SELECT * FROM documents WHERE user_id=? ORDER BY id DESC",(uid,)).fetchall()
    return render_template("documents.html", docs=docs)

@app.post("/documents/summarize/<int:doc_id>")
@login_required
def summarize_document(doc_id):
    with connect() as db:
        doc = db.execute("SELECT * FROM documents WHERE id=? AND user_id=?",(doc_id,session["user_id"])).fetchone()
    if not doc: return redirect(url_for("documents"))
    summary = ai_summarize(doc["extracted_text"])
    return render_template("document_summary.html", doc=doc, summary=summary)

@app.post("/documents/delete/<int:doc_id>")
@login_required
def delete_document(doc_id):
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=? AND user_id=?",(doc_id,session["user_id"]))
    flash("Document removed.", "success")
    return redirect(url_for("documents"))

@app.route("/assistant", methods=["GET", "POST"])
@login_required
def assistant():
    question, answer = "", ""

    if request.method == "POST":
        question = request.form.get("question", "").strip()

        if question:
            try:
                with connect() as db:
                    notes = db.execute(
                        "SELECT title, body FROM notes WHERE user_id=?",
                        (session["user_id"],)
                    ).fetchall()

                    tasks = db.execute(
                        "SELECT title, category, due_date, done FROM tasks WHERE user_id=?",
                        (session["user_id"],)
                    ).fetchall()

                tasks_context = "\n".join(
                    f"Task: {t['title']}, Category: {t['category']}, "
                    f"Due: {t['due_date']}, "
                    f"Status: {'Completed' if t['done'] else 'Pending'}"
                    for t in tasks
                )

                notes_context = "\n".join(
                    f"Title: {n['title']}\nContent: {n['body']}"
                    for n in notes
                )

                prompt = f"""
You are an intelligent digital workspace assistant.
Answer the user's question clearly and simply.

User Tasks:
{tasks_context}

User Notes:
{notes_context}

User Question:
{question}
"""

                response = requests.post(
                    "http://localhost:11434/api/generate",
                    json={
                        "model": "llama3.2:3b",
                        "prompt": prompt,
                        "stream": False
                    },
                    timeout=120
                )

                response.raise_for_status()
                answer = response.json().get("response", "No response received.")

            except requests.exceptions.ConnectionError:
                answer = "Please start Ollama and try again."

            except requests.exceptions.Timeout:
                answer = "AI response timed out. Please try again."

            except Exception as e:
                answer = f"Error: {e}"

    return render_template(
        "assistant.html",
        question=question,
        answer=answer
    )




@app.errorhandler(413)
def too_large(_):
    flash("File is too large. Maximum size is 5 MB.", "error")
    return redirect(url_for("documents"))

if __name__ == "__main__":
    initialize()
    app.run(debug=True)
