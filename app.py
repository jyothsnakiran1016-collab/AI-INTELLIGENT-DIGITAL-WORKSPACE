@app.route("/assistant", methods=["GET", "POST"])
@login_required
def assistant():

    question = ""
    answer = ""

    if request.method == "POST":

        question = request.form.get("question", "").strip()
        q = question.lower()

        if any(w in q for w in ["task", "todo", "pending"]):

            with connect() as db:
                n = db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE user_id=? AND done=0",
                    (session["user_id"],)
                ).fetchone()[0]

            answer = f"You currently have {n} pending task(s). Open the dashboard to manage them."

        elif any(w in q for w in ["note", "notes"]):

            answer = "Use Quick Notes on your dashboard to save information. You can edit or delete saved notes."

        elif any(w in q for w in ["summary", "summarize", "document", "pdf"]):

            answer = "Open Smart Summarizer to paste text, or Document Library to upload a text-based PDF or TXT file and summarize it."

        elif any(w in q for w in ["hello", "hi", "hey"]):

            answer = "Hello! I can guide you around tasks, notes, document uploads and text summarization."

        else:

            try:
                response = requests.post(
                    "http://127.0.0.1:11434/api/generate",
                    json={
                        "model": "llama3.2:3b",
                        "prompt": question,
                        "stream": False
                    },
                    timeout=120
                )

                response.raise_for_status()

                answer = response.json().get(
                    "response",
                    "No response from AI."
                )

            except requests.exceptions.ConnectionError:

                answer = "Ollama is not running. Please start Ollama and try again."

            except requests.exceptions.Timeout:

                answer = "AI is taking too long. Please try again."

            except requests.exceptions.RequestException:

                answer = "Something went wrong while connecting to AI."

    return render_template(
        "assistant.html",
        question=question,
        answer=answer
    )
