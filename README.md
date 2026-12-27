# Zippet

**Your cyber study buddy**

Zippet is a small AI chatbot that helps people study cybersecurity. The language model runs on
your own laptop with [Ollama](https://ollama.com), so there is no account, no API key
and no cost per message.

![The chat page with Zippet the robot next to an answer about phishing](docs/screenshot.jpg)

## What it does

- **Explain** mode explains a topic in simple words.
- **Quiz me** mode asks one question at a time and checks the answer.
- Answers appear while they are being written, and you can stop them halfway.
- Zippet, the robot on the side, reacts while you type, wait and read.
- Chats are never saved. Close or refresh the tab and the chat is gone.

## Run it on your own laptop

You need about 3 GB of free disk space. 8 GB of memory or more is a good idea.

### 1. Install the tools

- [Python](https://www.python.org/downloads/) 3.10 or newer. On Windows, tick **Add Python to PATH**.
- [Git](https://git-scm.com/downloads)
- [Ollama](https://ollama.com/download)

### 2. Download the model

Open the Ollama app, then run this in a terminal. The download is about 2 GB.

```
ollama pull llama3.2:3b
```

### 3. Download this project

```
git clone https://github.com/MasoomaZehra05/zippet.git
cd zippet
```

### 4. Install the packages

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Mac or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 5. Start the chatbot

Windows:

```powershell
.venv\Scripts\python main.py
```

Mac or Linux:

```bash
.venv/bin/python main.py
```

Open <http://127.0.0.1:8000> in your browser. Press `Ctrl+C` in the terminal to stop.
Next time, you only need step 5, with the Ollama app open.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "Ollama is not running" | Open the Ollama app, then press **Check again**. |
| "The model is missing" | Run `ollama pull llama3.2:3b`. |
| Answers are very slow | Close other programs, or use the smaller model below. |
| "Address already in use" | The chatbot is already running in another terminal. |

To use the smaller model, run `ollama pull llama3.2:1b` and change `MODEL` at the top of
`chatbot.py` to `llama3.2:1b`.

## How it works

1. The page sends your question and the latest messages to the backend.
2. The backend checks them, adds the study instructions and passes them to Ollama.
3. Ollama writes the answer in small pieces, and the page shows each piece straight away.

| File | What it is for |
| --- | --- |
| `main.py` | Starts the website and receives the questions |
| `chatbot.py` | Holds the instructions and talks to Ollama |
| `security.py` | Safety checks and limits |
| `static/` | The chat page and Zippet |
| `tests/` | Checks that the chat, privacy and safety rules work |

## Privacy

There is no database, no login, no cookies and no chat log. The chat lives only in the
open tab. While you chat, the app and Ollama hold it in memory, and Ollama clears its copy
when it unloads the model, normally about five minutes after the last question.

## Security

- **Only on your laptop:** the app cannot be reached from other devices.
- **Other websites are kept out:** requests from other sites or unknown addresses are refused.
- **Strict browser rules:** only the project's own scripts can run, and answers are always shown as plain text.
- **Limits:** message size, answer length, questions per minute and answers at the same time.
- **Prompt injection:** visitors cannot send system instructions, hidden characters are removed,
  and the model has no access to files, tools or passwords.
- **Quiet errors:** error messages never repeat what someone typed.
- **Automatic checks:** every pull request runs the tests and looks for unsafe packages.

No chatbot is perfectly safe. A clever message can still make a language model say something
odd or wrong, so check important facts. Before putting this online for everyone, add HTTPS
and a limit that also works across several servers.

## Run the tests

The tests use a pretend Ollama, so the model is not needed.

```powershell
.venv\Scripts\python -m unittest discover tests
```
