
import os
import hmac
import hashlib
import time
import random

from flask import Flask, request, jsonify
from dotenv import load_dotenv

# Reuse the existing TharunBot document search
from app import answer_question

load_dotenv()

SIGNING_SECRET = os.getenv("SLACK_SIGNING_SECRET")

if not SIGNING_SECRET:
    raise ValueError("SLACK_SIGNING_SECRET is missing from .env")

server = Flask(__name__)


# ==========================================
# VERIFY SLACK REQUEST SIGNATURE
# ==========================================

def verify_slack_request(req):

    timestamp = req.headers.get("X-Slack-Request-Timestamp", "")
    signature = req.headers.get("X-Slack-Signature", "")

    if not timestamp or not signature:
        return False

    try:
        if abs(time.time() - int(timestamp)) > 60 * 5:
            return False
    except ValueError:
        return False

    body = req.get_data(as_text=True)

    basestring = f"v0:{timestamp}:{body}"

    expected = "v0=" + hmac.new(
        SIGNING_SECRET.encode(),
        basestring.encode(),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected, signature)


# ==========================================
# SLACK SLASH COMMAND ENDPOINT
# ==========================================

@server.route("/slack/commands", methods=["POST"])
def slack_commands():

    if not verify_slack_request(request):
        return jsonify({"text": "Request verification failed."}), 401

    command = request.form.get("command", "")
    question = request.form.get("text", "").strip()

    if command == "/askdocs":

        if not question:
            return jsonify({
                "response_type": "ephemeral",
                "text": "Please enter a question. Example: /askdocs How do I apply for leave?"
            })

        try:
            answer = answer_question(question)

            return jsonify({
                "response_type": "ephemeral",
                "text": answer
            })

        except Exception:
            server.logger.exception("Error processing /askdocs")

            return jsonify({
                "response_type": "ephemeral",
                "text": "Sorry, an error occurred while searching the documents."
            })

    elif command == "/compliment":

        compliments = [
            "You are doing a great job!",
            "Your teamwork makes a difference!",
            "Keep up the excellent work!",
            "Your dedication is appreciated!",
            "You bring great energy to the team!"
        ]

        return jsonify({
            "response_type": "in_channel",
            "text": random.choice(compliments)
        })

    elif command == "/help":

        return jsonify({
            "response_type": "ephemeral",
            "text": (
                "*Welcome to TharunBot!*\n\n"
                "â€¢ `/askdocs question` - Search team documentation\n"
                "â€¢ `/compliment` - Receive a compliment\n"
                "â€¢ `/help` - Show available commands"
            )
        })

    return jsonify({
        "response_type": "ephemeral",
        "text": "Unknown command."
    })


# ==========================================
# HEALTH CHECK
# ==========================================

@server.route("/", methods=["GET"])
def home():
    return "TharunBot HTTP server is running!"


# ==========================================
# START HTTP SERVER
# ==========================================

@server.route("/slack/events", methods=["POST"])
def slack_events():

    if not verify_slack_request(request):
        return jsonify({"error": "Invalid signature"}), 401

    data = request.get_json(silent=True) or {}

    if data.get("type") == "url_verification":
        return jsonify({"challenge": data.get("challenge")})

    if data.get("type") == "event_callback":

        event = data.get("event", {})

        if event.get("type") == "app_mention":

            text = event.get("text", "")
            channel = event.get("channel")
            thread_ts = event.get("thread_ts") or event.get("ts")

            question = text.split(">", 1)[-1].strip()

            if not question:
                answer = "Hello! Ask me a question about team documentation."
            else:
                answer = answer_question(question)

            from slack_sdk import WebClient

            client = WebClient(token=os.getenv("SLACK_BOT_TOKEN"))

            client.chat_postMessage(
                channel=channel,
                thread_ts=thread_ts,
                text=answer
            )

    return jsonify({"ok": True})

if __name__ == "__main__":
    server.run(
        host="0.0.0.0",
        port=3000,
        debug=False
    )


