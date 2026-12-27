// What Zippet says in each mood.
const ROBOT_LINES = {
  idle: "Hi, I'm Zippet! Ask me about cybersecurity, or let me quiz you. I never save our chats.",
  listening: "I'm listening…",
  thinking: "Scanning my circuits…",
  talking: "Here's what I know.",
  finished: "Does that help? Ask me more, or try a quiz.",
  forgetting: "Memory wiped. What chat?",
  worried: "Hmm, something is stuck.",
};
let robotTimer = null;

// Changes Zippet's face, movement and words.
function setMood(mood) {
  clearTimeout(robotTimer);
  document.querySelector("#robot").dataset.mood = mood;
  document.querySelector("#robot-says").textContent = ROBOT_LINES[mood];
  if (mood === "forgetting") robotTimer = setTimeout(() => setMood("idle"), 2200);
}
