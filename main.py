"""Starts the website and connects the chat page to the chatbot."""

from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

import chatbot
import security

STATIC = Path(__file__).parent / "static"

# The automatic API pages are off because visitors do not need them.
app = FastAPI(title="Zippet", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.add_middleware(security.BodyLimit)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.add_middleware(security.SecurityHeaders)

rate_limiter = security.RateLimiter()
chat_slots = security.ChatSlots()


# Cleans the text and refuses it when nothing readable is left.
def check_text(text: str) -> str:
    text = security.clean_text(text)
    if not text:
        raise ValueError("The message is empty.")
    return text


# One message in the chat, from the person or from the robot.
class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(max_length=4000), AfterValidator(check_text)]


# Everything the page sends when someone asks a question.
class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
            chat_slots.give_back()


# Says that a request was wrong without repeating what the person typed.
@app.exception_handler(RequestValidationError)
def bad_request(request: Request, error: RequestValidationError):
    return JSONResponse({"detail": "That message could not be read. Please try a shorter one."}, 422)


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
def chat(question: ChatRequest, request: Request):
    if not security.is_same_site(request.headers):
        raise HTTPException(403, "Questions can only be sent from the chat page.")
    if not rate_limiter.allow(request.client.host):
        raise HTTPException(429, "That was a lot of questions. Please wait a minute.")
    if not chat_slots.take():
        raise HTTPException(503, "Zippet is still busy with another answer. Please try again.")
    try:
        messages = [message.model_dump() for message in question.messages]
        answer = chatbot.ask_ollama(question.mode, messages)
    except chatbot.ChatError as error:
        chat_slots.give_back()
        raise HTTPException(503, str(error)) from error
    except BaseException:
        chat_slots.give_back()
        raise
    return AnswerStream(answer)


if __name__ == "__main__":
    # The access log is off, so visits are not written down anywhere.
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False, server_header=False)
