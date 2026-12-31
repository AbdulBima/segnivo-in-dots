# Segnivo in dots

An email dashboard where every contact is a dot. Ask a question and the dots rearrange to show the answer.
The assistant names its sources and asks before it changes anything.

**[Open the demo](https://dots.abdulbima.com)**, which uses the built-in answers, or the [version with live Claude](https://claude.ai/artifact/KTEjH14EVQUoMpNCM3vMfM).

![12,480 contacts drawn as dots, with this week's readers in the middle](docs/everyone.png)

| Best hour to send | An envelope made of the people it goes to |
|---|---|
| ![Opening hours drawn as a clock of dots](docs/hours.png) | ![An email draft rising from an envelope of 462 dots](docs/write.png) |

This is an unofficial concept, not made by or for Segnivo. The shop, contacts and figures are made up, and it sends no email.

## Run it

```sh
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m scripts.build_page
uvicorn app.main:app
```

Open http://127.0.0.1:8000. The API is documented at `/docs`. The first run downloads the embedding model (about 80 MB) and checks its SHA-256.

With Docker, `docker compose up --build` also starts a Qdrant server and keeps the data between restarts.

Without credentials the assistant uses a rule-based engine. To use Claude (`claude-opus-5-6`), set `ANTHROPIC_API_KEY`
in the environment. Never commit it.

## How a question is answered

```
question -> engine (Claude or rules) -> tools -> answer -> figure check -> page
                                          |
                                          +-> proposal -> a person approves -> database
```

| Part | File |
|---|---|
| Tool loop, fallback, structured output for drafts | `app/agent.py` |
| Tools, with Pydantic-checked input | `app/tools.py`, `app/schemas.py` |
| Document search: MiniLM embeddings, Qdrant, then a shared-word boost | `app/knowledge.py`, `app/embedder.py` |
| Failure messages: status code first, then logistic regression on embeddings | `app/bounces.py` |
| Check that figures in an answer came from the data | `app/grounding.py` |
| SQLite data, proposals and audit trail | `app/store.py` |
| REST API | `app/main.py` |
| Main page, where every contact is a dot. Plain JavaScript and canvas | `web/dots.html` |
| Standard dashboard, served at `/standard` | `web/index.html` |
| Sample data and assistant code shared by both pages | `web/core.js` |

## Choices worth questioning

- **Changes are proposals.** The model has no tool that writes to the schedule. A prompt injection can create a suggestion, never a change.
- **The tool loop is written by hand** rather than with LangChain. It is about 30 lines, and errors, limits and approval are visible in one place.
- **Claude failing is expected.** On an error, refusal or timeout the rules engine answers, and the page says which engine replied.
- **Best send time is an estimate**, a formula over a sample opening pattern. It is not a trained model.

## Tests

```sh
python -m pytest -q
python -m evals.run                    # rule-based engine
python -m evals.run --engine claude    # needs a key, makes paid calls
```

The evaluation covers search, tool choice, figures, approval and failure causes. `evals/latest.json` holds the last saved run,
and the page shows it with every miss.

Limits to know about:

- The saved scores are for the rules engine. The Claude engine is tested through the real SDK against a local stand-in server, not scored on live replies.
- The question set is small, and the rules were written with most of it in view. "Reworded question finds its guide" is the fairest search score,
  though its spoofing question led to a new guide passage.
- The 66 failure messages were written for this project in the style of real server replies. Scores use five-fold cross-validation.
- There are no user accounts or rate limits. Add both before putting it on the open internet with a key.
