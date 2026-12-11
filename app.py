
import os
import re
import random
import logging
from pathlib import Path
from collections import defaultdict

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ==================================================
# 1. CONFIGURATION
# ==================================================

load_dotenv()

SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN")
SLACK_APP_TOKEN = os.getenv("SLACK_APP_TOKEN")

DOCS_DIR = Path(os.getenv("DOCS_DIR", "docs"))

if not SLACK_BOT_TOKEN or not SLACK_APP_TOKEN:
    raise ValueError(
        "Slack tokens missing. Check your .env file."
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

logger = logging.getLogger(__name__)

app = App(token=SLACK_BOT_TOKEN)


# ==================================================
# 2. GLOBAL STORAGE
# ==================================================

DOCUMENT_INDEX = []
DOCUMENT_TIMESTAMPS = {}

THREAD_MEMORY = defaultdict(list)

MAX_MEMORY_MESSAGES = 10

FALLBACK_ANSWER = (
    "I couldn't find a reliable answer in the "
    "team documentation.\n\n"
    "Please contact your team manager or the "
    "relevant support team for assistance."
)

MIN_RELEVANCE_SCORE = 0.12


# ==================================================
# 3. LOAD DOCUMENTS
# ==================================================

def load_docs():

    documents = []

    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    for file_path in DOCS_DIR.glob("*.md"):

        try:

            content = file_path.read_text(
                encoding="utf-8"
            )

            documents.append({
                "filename": file_path.name,
                "content": content
            })

        except OSError:

            logger.exception(
                "Could not read document: %s",
                file_path.name
            )

    return documents


# ==================================================
# 4. SPLIT DOCUMENTS INTO SECTIONS
# ==================================================

def split_sections(content):

    lines = content.splitlines()

    sections = []
    current_section = []

    for line in lines:

        stripped = line.strip()

        if stripped.startswith("#") and current_section:

            section_text = "\n".join(
                current_section
            ).strip()

            if section_text:
                sections.append(section_text)

            current_section = [stripped]

        else:

            current_section.append(line)

    final_section = "\n".join(
        current_section
    ).strip()

    if final_section:
        sections.append(final_section)

    # Split long sections into smaller paragraphs
    chunks = []

    for section in sections:

        paragraphs = re.split(
            r"\n\s*\n",
            section
        )

        current_heading = ""

        for paragraph in paragraphs:

            paragraph = paragraph.strip()

            if not paragraph:
                continue

            if paragraph.startswith("#"):

                current_heading = paragraph
                continue

            if current_heading:

                paragraph = (
                    current_heading + "\n" + paragraph
                )

                current_heading = ""

            chunks.append(paragraph)

        if current_heading:
            chunks.append(current_heading)

    return chunks


# ==================================================
# 5. BUILD DOCUMENT INDEX
# ==================================================

def build_index():

    global DOCUMENT_INDEX
    global DOCUMENT_TIMESTAMPS

    documents = load_docs()

    new_index = []
    new_timestamps = {}

    for document in documents:

        filename = document["filename"]

        file_path = DOCS_DIR / filename

        stat = file_path.stat()

        new_timestamps[filename] = (
            stat.st_mtime_ns,
            stat.st_size
        )

        sections = split_sections(
            document["content"]
        )

        for section in sections:

            new_index.append({
                "filename": filename,
                "text": section
            })

    DOCUMENT_INDEX = new_index

    DOCUMENT_TIMESTAMPS = new_timestamps

    logger.info(
        "Loaded %d document sections from %d files.",
        len(DOCUMENT_INDEX),
        len(documents)
    )


# ==================================================
# 6. AUTOMATIC DOCUMENT REFRESH
# ==================================================

def refresh_index():

    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    current_files = {}

    for file_path in DOCS_DIR.glob("*.md"):

        stat = file_path.stat()

        current_files[file_path.name] = (
            stat.st_mtime_ns,
            stat.st_size
        )

    if current_files != DOCUMENT_TIMESTAMPS:

        logger.info(
            "Document changes detected. Updating index."
        )

        build_index()


# ==================================================
# 7. TF-IDF DOCUMENT SEARCH
# ==================================================

def retrieve(question):

    refresh_index()

    if not DOCUMENT_INDEX:
        return []

    if not question or not question.strip():
        return []

    documents = [
        section["text"]
        for section in DOCUMENT_INDEX
    ]

    try:

        vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True
        )

        document_matrix = vectorizer.fit_transform(
            documents
        )

        question_vector = vectorizer.transform(
            [question]
        )

        # Reject questions with no recognised terms
        if question_vector.nnz == 0:
            return []

        scores = cosine_similarity(
            question_vector,
            document_matrix
        ).flatten()

    except ValueError:

        logger.exception(
            "TF-IDF search failed."
        )

        return []

    ranked_indices = scores.argsort()[::-1]

    results = []

    for index in ranked_indices:

        score = float(scores[index])

        # Ignore weak matches
        if score < MIN_RELEVANCE_SCORE:
            continue

        results.append({
            "filename": DOCUMENT_INDEX[index]["filename"],
            "text": DOCUMENT_INDEX[index]["text"],
            "score": score
        })

        if len(results) >= 3:
            break

    return results


# ==================================================
# 8. GENERATE ANSWER
# ==================================================

def answer_question(question):

    results = retrieve(question)

    if not results:

        return FALLBACK_ANSWER

    answer_parts = []

    for result in results:

        answer_parts.append(
            result["text"]
        )

    sources = sorted({
        result["filename"]
        for result in results
    })

    answer = "\n\n".join(answer_parts)

    answer += (
        "\n\nSource: "
        + ", ".join(sources)
    )

    return answer


# ==================================================
# 9. /ASKDOCS COMMAND
# ==================================================

@app.command("/askdocs")
def askdocs(ack, command, respond):

    ack()

    question = command.get(
        "text", ""
    ).strip()

    if not question:

        respond(
            response_type="ephemeral",
            text=(
                "Please enter a question.\n"
                "Example: /askdocs How do I apply for leave?"
            )
        )

        return

    try:

        answer = answer_question(question)

        respond(
            response_type="ephemeral",
            text=answer
        )

    except Exception:

        logger.exception(
            "Error in askdocs command."
        )

        respond(
            response_type="ephemeral",
            text="Sorry, something went wrong. Please try again."
        )


# ==================================================
# 10. /COMPLIMENT COMMAND
# ==================================================

@app.command("/compliment")
def compliment(ack, command, respond):

    ack()

    compliments = [
        "You are doing a great job!",
        "Your teamwork makes a difference!",
        "Keep up the excellent work!",
        "Your dedication is appreciated!",
        "You bring great energy to the team!"
    ]

    respond(
        response_type="in_channel",
        text=random.choice(compliments)
    )


# ==================================================
# 11. /HELP COMMAND
# ==================================================

@app.command("/help")
def help_command(ack, respond):

    ack()

    message = (
        "*Welcome to TharunBot!*\n\n"
        "*Available commands:*\n"
        "• `/askdocs question` - Search team documents\n"
        "• `/compliment` - Receive a compliment\n"
        "• `/help` - Show available commands\n\n"
        "You can also mention Docs Agent in a channel "
        "to ask a documentation question."
    )

    respond(
        response_type="ephemeral",
        text=message
    )


# ==================================================
# 12. SLACK APP MENTION HANDLER
# ==================================================

@app.event("app_mention")
def on_mention(event, say, logger):

    logger.info(
        "APP MENTION RECEIVED: %s",
        event
    )

    channel = event.get("channel")
    user = event.get("user")

    thread_ts = (
        event.get("thread_ts")
        or event.get("ts")
    )

    if not channel or not user or not thread_ts:

        logger.warning(
            "Missing Slack event information."
        )

        return

    question = re.sub(
        r"<@[^>]+>",
        "",
        event.get("text", "")
    ).strip()

    if not question:

        say(
            text="Hello! Ask me a question about team documentation.",
            channel=channel,
            thread_ts=thread_ts
        )

        return

    memory_key = (channel, thread_ts)

    try:

        # Search using the current question only.
        # This prevents unrelated earlier questions
        # from affecting search accuracy.

        answer = answer_question(question)

        logger.info(
            "Generated answer: %s",
            answer
        )

        # Send answer to the original thread

        say(
            text=answer,
            channel=channel,
            thread_ts=thread_ts
        )

        logger.info(
            "Slack reply sent successfully."
        )

        # Store history without mixing it into search

        THREAD_MEMORY[memory_key].append({
            "question": question,
            "answer": answer
        })

        THREAD_MEMORY[memory_key] = (
            THREAD_MEMORY[memory_key][-MAX_MEMORY_MESSAGES:]
        )

        logger.info(
            "Thread memory updated."
        )

    except Exception:

        logger.exception(
            "Error while processing app mention."
        )

        try:

            say(
                text=(
                    "Sorry, I encountered an error "
                    "while searching the documents."
                ),
                channel=channel,
                thread_ts=thread_ts
            )

        except Exception:

            logger.exception(
                "Could not send error message to Slack."
            )


# ==================================================
# 13. START THARUNBOT
# ==================================================

if __name__ == "__main__":

    logger.info(
        "Starting TharunBot without OpenAI API..."
    )

    build_index()

    handler = SocketModeHandler(
        app,
        SLACK_APP_TOKEN
    )

    handler.start()
