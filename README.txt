AI-POWERED INTELLIGENT DIGITAL WORKSPACE
INNOVEXA - Upgraded B.Tech project

FEATURES
- User registration and login (passwords stored as hashes)
- Personal dashboard with task and note statistics
- Task add, complete, delete, category and due date
- Quick notes add, edit and delete
- Search tasks and notes
- Extractive text summarizer using word-frequency NLP
- PDF/TXT upload, text extraction and document summarization
- Rule-based workspace assistant
- SQLite database; each user's records are separated

TECHNOLOGY
Python 3, Flask, SQLite, HTML, CSS, JavaScript, pypdf

WINDOWS 11 SETUP
1. Extract the ZIP.
2. Open the project folder in File Explorer.
3. Click the address bar, type cmd and press Enter.
4. Run:
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python app.py
5. Open http://127.0.0.1:5000
6. Register an account and log in.

IMPORTANT
- Internet is not required for local operation after packages are installed.
- PDF text extraction works for text-based PDFs. Scanned/image-only PDFs need OCR, which is not included.
- The summarizer is extractive NLP, not a trained generative AI model.
- The assistant is rule-based, not a generative AI chatbot.
- For deployment, set a strong WORKSPACE_SECRET environment variable, turn debug off,
  use HTTPS and add CSRF protection/rate limiting.
- Data is stored locally in workspace.db. Do not delete it if you want to keep your records.
