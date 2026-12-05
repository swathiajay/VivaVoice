# VivaVoice

VivaVoice is a Streamlit application for practical-exam and viva preparation. Students can upload a lab manual, search its contents, generate questions, practise typed answers, and review saved scores.

## Requirements

- Python 3.11 or newer
- The packages listed in `requirements.txt`
- Internet access is optional for the built-in question generator and TF-IDF answer-evaluation fallback

## Install and run on Windows

Open PowerShell in the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit, normally `http://localhost:8501`. Register a student account in the app, then use **Lab Analyzer** to upload a text-based PDF and generate practice questions.

If PowerShell prevents virtual-environment activation, run the commands through the environment's interpreter instead:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Database

SQLite tables are initialized automatically at startup. By default, the database is stored at `database/vivavoice.db`. To choose another location, set `VIVAVOICE_DB_PATH` before starting Streamlit:

```powershell
$env:VIVAVOICE_DB_PATH = "D:\VivaVoiceData\vivavoice.db"
streamlit run app.py
```

Back up this file before replacing or redeploying the project. On a hosting platform, put it on persistent storage; many hosted application filesystems are temporary and can lose SQLite data on restart. This project uses a local SQLite file and is intended to run as a single application instance.

## Optional AI and voice services

- **Question generation:** Ollama is optional. When it is unavailable, Lab Analyzer uses the built-in question generator.
- **AI Viva Coach:** Uses an Ollama server. Set `OLLAMA_URL` to a server reachable from the application and optionally set `OLLAMA_MODEL` to a model available there. `localhost` refers to the machine running the app.
- **Sentence-BERT:** Optional. Without `sentence-transformers` and a locally available `all-MiniLM-L6-v2` model, answer evaluation uses the TF-IDF fallback. The app does not download the model during normal use. To set up the optional model, install `sentence-transformers` and run `python -m modules.setup_models` while connected to the internet.
- **Voice answers:** Require the `SpeechRecognition` package and an internet connection to Google's speech-recognition service. Typed answers do not require this service.

## Code Practice safety

Python and Java execution are disabled by default because the current local subprocess runner is not isolated from the application host. Keep this default for any public or shared deployment. For a private, trusted local demo only, set `VIVAVOICE_ENABLE_UNSAFE_CODE_EXECUTION=1` before starting the app; enabling it permits submitted Python/Java code to run with the app user's permissions. SQL practice uses a temporary in-memory database with execution-time and output limits.

The separate Docker-based runner in `terminal_server/server.py` is not connected to the Streamlit Code Practice page. Do not expose that server publicly without separately configuring and securing its deployment.

## Online deployment notes

The Streamlit app can be hosted with `app.py` as its entry point after installing `requirements.txt`. Configure environment variables in the host's settings rather than relying on a local `.env` file. Use persistent storage for SQLite if practice history must survive restarts. Ollama and any optional local model must be reachable or present on the deployed host; otherwise their features are unavailable and the built-in/TF-IDF fallbacks are used where supported.
