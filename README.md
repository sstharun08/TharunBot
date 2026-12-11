# TharunBot - Team Documentation Slack Agent

TharunBot is a Python-powered Slack assistant that answers questions using internal Markdown documentation.

## Features
- /askdocs - Search team documentation.
- /help - Display available commands.
- /compliment - Send a random compliment.
- @Docs Agent - Ask documentation questions through Slack mentions and threads.
- TF-IDF document search with relevance filtering.
- Source filename attribution and fallback responses.
- Reads documentation from the docs folder.

## Technology
- Python
- Slack Bolt and Slack SDK
- Flask
- Scikit-learn (TF-IDF and cosine similarity)

## Run locally
1. Create and activate a Python virtual environment.
2. Install dependencies: `pip install -r requirements.txt`
3. Configure Slack credentials in a local `.env` file.
4. Start the HTTP server: `python http_app.py`
5. Configure Slack Events and slash command Request URLs to point to your public server.

## Documentation
Team reference documents are stored in the docs folder.

## Security
Never commit or share `.env` files or Slack tokens.

## Limitations
Answers are based on the available documentation. This project uses local TF-IDF retrieval and does not require a paid AI API.
