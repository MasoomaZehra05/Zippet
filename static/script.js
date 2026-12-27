// The chat only lives in these variables, so closing the tab wipes it.
let messages = [];
let mode = "explain";
let controller = null;

const MAX_HISTORY = 12;
const MAX_LENGTH = 4000;

// A shorter way to find something on the page.
const find = (selector) => document.querySelector(selector);

// Shows a message at the top of the page, or hides it when there is no text.
function showBanner(text) {
  find("#banner span").textContent = text;
  find("#banner").hidden = !text;
}

// Shows text safely and turns **bold** and `code` into real formatting.
function showText(element, text) {
  element.replaceChildren();
  for (const part of text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/)) {
    if (/^\*\*[^*]+\*\*$/.test(part)) {
      const bold = document.createElement("strong");
      bold.textContent = part.slice(2, -2);
      element.append(bold);
    } else if (/^`[^`]+`$/.test(part)) {
      const code = document.createElement("code");
      code.textContent = part.slice(1, -1);
      element.append(code);
    } else {
      element.append(part);
    }
  }
}

// Adds one message to the page and returns it.
function addBubble(role, text) {
  const bubble = document.createElement("div");
  bubble.className = `message ${role}`;
  showText(bubble, text);
  find("#messages").append(bubble);
  find("#welcome").hidden = true;
  return bubble;
}

// Moves the chat down to the newest message.
function scrollDown() {
  find("#log").scrollTop = find("#log").scrollHeight;
}

// Turns buttons on or off depending on whether an answer is being written.
function drawControls() {
  const busy = Boolean(controller);
  find("#send").hidden = busy;
  find("#stop").hidden = !busy;
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.disabled = busy;
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  }
}

// Makes the text box grow with what you type.
function resizeInput() {
  const input = find("#input");
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight + 2}px`;
}

// Forgets the whole chat and goes back to the welcome screen.
function clearChat() {
  controller?.abort();
  controller = null;
  messages = [];
  find("#messages").replaceChildren();
  find("#input").value = "";
  find("#welcome").hidden = false;
  showBanner("");
  resizeInput();
  drawControls();
  setMood("forgetting");
}

// Asks the backend if Ollama and the model are ready.
async function checkStatus() {
  try {
    const status = await (await fetch("/api/status")).json();
    if (!status.running) showBanner("Ollama is not running. Start the Ollama app, then check again.");
    else if (!status.model_ready) showBanner(`The model is missing. Run: ollama pull ${status.model}`);
    else showBanner("");
    setMood(status.running && status.model_ready ? "idle" : "worried");
  } catch {
    showBanner("The chatbot server is not running. Start it again, then check again.");
    setMood("worried");
  }
}

// Sends the chat to the backend and shows the answer as it arrives.
async function readAnswer(bubble, signal) {
  const recent = messages.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content: content.slice(0, MAX_LENGTH) }));
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, messages: recent }),
    signal,
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(typeof problem.detail === "string" ? problem.detail : "Something went wrong. Please try again.");
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    const log = find("#log");
    if (!bubble.answer) setMood("talking");
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    bubble.answer += value;
    bubble.classList.remove("waiting");
    showText(bubble, bubble.answer);
    if (atBottom) scrollDown();
  }
}

// Handles one full turn: your question, the answer, and any error.
async function sendMessage(text) {
  const question = text.trim();
  if (controller || !question) return;
  const turn = new AbortController();
  controller = turn;
  messages.push({ role: "user", content: question });
  find("#input").value = "";
  resizeInput();
  showBanner("");
  drawControls();
  setMood("thinking");
  const mine = addBubble("user", question);
  const bubble = addBubble("assistant waiting", "Thinking… the first answer can take a little longer.");
  bubble.answer = "";
  scrollDown();

  let problem = "";
  try {
    await readAnswer(bubble, turn.signal);
    if (!bubble.answer) problem = "The model sent an empty answer. Please try again.";
  } catch (error) {
    if (error.name !== "AbortError") {
      problem = error instanceof TypeError ? "The connection to the chatbot was lost." : error.message;
    }
  }

  // The chat was cleared while we were waiting, so there is nothing left to update.
  if (controller !== turn) return;
  controller = null;
  if (bubble.answer) {
    messages.push({ role: "assistant", content: bubble.answer });
  } else {
    // Nothing came back, so put the question back in the box to try again.
    messages.pop();
    mine.remove();
    bubble.remove();
    find("#welcome").hidden = messages.length > 0;
    find("#input").value = question;
    resizeInput();
  }
  showBanner(problem);
  setMood(problem ? "worried" : "finished");
  drawControls();
  find("#input").focus();
}

// Grows the text box and makes Zippet look over while you type.
function handleTyping() {
  resizeInput();
  if (controller) return;
  if (find("#input").value) setMood("listening");
  else setMood(messages.length ? "finished" : "idle");
}

// Sends the message with Enter, while Shift + Enter makes a new line.
function handleKey(event) {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  sendMessage(event.target.value);
}

// Switches between explaining and quizzing.
function changeMode(newMode) {
  mode = newMode;
  drawControls();
}

// Connects every button and box to its function.
function start() {
  find("#form").addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(find("#input").value);
  });
  find("#input").addEventListener("input", handleTyping);
  find("#input").addEventListener("keydown", handleKey);
  find("#stop").addEventListener("click", () => controller?.abort());
  find("#clear").addEventListener("click", clearChat);
  find("#retry").addEventListener("click", checkStatus);
  for (const button of document.querySelectorAll(".ideas button")) {
    button.addEventListener("click", () => sendMessage(button.textContent));
  }
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.addEventListener("click", () => changeMode(button.dataset.mode));
  }
  // Wipe the chat when leaving, so the back button cannot bring it back.
  window.addEventListener("pagehide", clearChat);
  drawControls();
  checkStatus();
}

start();
