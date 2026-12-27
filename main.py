"""Starts the website and connects the chat page to the chatbot."""

from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import chatbot

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Zippet")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# One message in the chat, from the person or from the robot.
class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


# Everything the page sends when someone asks a question.
class ChatRequest(BaseModel):
    mode: Literal["explain", "quiz"] = "explain"
    messages: list[Message] = Field(min_length=1, max_length=chatbot.MAX_HISTORY)


# Closes the Ollama connection when the answer ends or the visitor leaves.
class AnswerStream(StreamingResponse):
    # Remembers which connection has to be closed later.
    def __init__(self, answer):
        super().__init__(chatbot.read_answer(answer), media_type="text/plain; charset=utf-8")
        self.answer = answer

    # Sends the answer, then always tidies up, even if the tab was closed.
    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.answer.close()


# Shows the chat page.
@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


# Tells the page whether the chatbot is ready to talk.
@app.get("/api/status")
def status():
    return chatbot.check_ollama()


# Takes a question and streams the answer back without saving either one.
@app.post("/api/chat")
def chat(request: ChatRequest):
    messages = [message.model_dump() for message in request.messages]
    try:
        answer = chatbot.ask_ollama(request.mode, messages)
    except chatbot.ChatError as error:
        raise HTTPException(503, str(error)) from error
    return AnswerStream(answer)


if __name__ == "__main__":
    # The access log is off, so visits are not written down anywhere.
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False, server_header=False)
