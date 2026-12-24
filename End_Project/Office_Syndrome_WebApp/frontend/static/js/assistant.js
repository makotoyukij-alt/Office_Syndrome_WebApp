const questionList = document.getElementById("assistantQuestions");
const assistantMessage = document.getElementById("assistantMessage");
const chatLog = document.getElementById("assistantChatLog");
const chatForm = document.getElementById("assistantForm");
const chatInput = document.getElementById("assistantInput");
const sendButton = document.getElementById("assistantSend");
const loadOlderButton = document.getElementById("loadOlderMessages");
let oldestMessageId = null;
let hasOlderMessages = false;
let loadingOlderMessages = false;

function renderMessages(items, prepend = false) {
  const previousHeight = chatLog.scrollHeight;
  const fragment = document.createDocumentFragment();
  for (const item of items) {
    const message = document.createElement("article");
    message.className = `chat-message chat-${item.role}`;
    const label = document.createElement("strong");
    label.textContent = item.role === "user" ? "คุณ" : "ผู้ช่วย";
    const content = document.createElement("p");
    content.textContent = item.content;
    message.append(label, content);
    fragment.appendChild(message);
  }
  if (prepend) {
    chatLog.prepend(fragment);
    chatLog.scrollTop = chatLog.scrollHeight - previousHeight;
  } else {
    chatLog.appendChild(fragment);
    chatLog.scrollTop = chatLog.scrollHeight;
  }
  if (items.length) oldestMessageId = items[0].id;
}

async function loadHistory(beforeId = null) {
  if (loadingOlderMessages) return;
  loadingOlderMessages = true;
  loadOlderButton.disabled = true;
  try {
    const params = new URLSearchParams({ limit: "50" });
    if (beforeId) params.set("before_id", String(beforeId));
    const response = await fetch(`/api/v1/assistant/history?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "โหลดประวัติแชทไม่สำเร็จ");
    renderMessages(data.items, Boolean(beforeId));
    hasOlderMessages = data.has_more;
    loadOlderButton.hidden = !hasOlderMessages;
    if (!beforeId && data.items.length === 0) {
      assistantMessage.textContent = "เลือกคำถามด้านบนหรือพิมพ์คำถามเพื่อเริ่มแชท";
    }
  } catch (error) {
    assistantMessage.textContent = error.message;
  } finally {
    loadingOlderMessages = false;
    loadOlderButton.disabled = false;
  }
}

async function loadQuestions() {
  try {
    const response = await fetch("/api/v1/assistant/questions");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "โหลดคำถามไม่สำเร็จ");
    questionList.replaceChildren();
    for (const question of data.items) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = question.label;
      button.addEventListener("click", () => askQuestion(question));
      questionList.appendChild(button);
    }
  } catch (error) {
    assistantMessage.textContent = error.message;
  }
}

async function askQuestion(question) {
  await sendQuestion("/api/v1/assistant/ask", { question_id: question.id });
}

async function sendFreeformQuestion(text) {
  await sendQuestion("/api/v1/assistant/chat", { question: text });
}

async function sendQuestion(endpoint, payload) {
  assistantMessage.textContent = "กำลังคิดคำตอบ…";
  sendButton.disabled = true;
  const questionButtons = questionList.querySelectorAll("button");
  questionButtons.forEach((button) => {
    button.disabled = true;
  });
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "ไม่สามารถตอบคำถามได้");
    renderMessages(data.items);
    assistantMessage.textContent = "";
  } catch (error) {
    assistantMessage.textContent = error.message;
  } finally {
    sendButton.disabled = false;
    questionButtons.forEach((button) => {
      button.disabled = false;
    });
  }
}

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = chatInput.value.trim();
  if (!question) return;
  chatInput.value = "";
  sendFreeformQuestion(question);
});

loadOlderButton.addEventListener("click", () => {
  if (hasOlderMessages && oldestMessageId) loadHistory(oldestMessageId);
});

loadHistory();
loadQuestions();
