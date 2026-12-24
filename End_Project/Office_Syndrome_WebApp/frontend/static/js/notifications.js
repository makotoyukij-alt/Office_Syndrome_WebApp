const notificationList = document.getElementById("notificationList");
const notificationMessage = document.getElementById("notificationMessage");
const unreadCount = document.getElementById("unreadCount");
const enableNotificationsButton = document.getElementById(
  "enableBrowserNotifications",
);

let knownNotifications = [];
let lastNotificationId = 0;
let initialized = false;

function renderNotifications(items) {
  notificationList.replaceChildren();
  for (const item of items) {
    const entry = document.createElement("li");
    entry.className = item.is_read ? "notification read" : "notification";

    const content = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `${item.type} · ${item.severity}`;
    const message = document.createElement("p");
    message.textContent = item.message;
    const created = document.createElement("small");
    created.textContent = new Date(item.created_at).toLocaleString("th-TH");
    content.append(title, message, created);
    entry.appendChild(content);

    if (!item.is_read) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "ทำเครื่องหมายว่าอ่านแล้ว";
      button.addEventListener("click", () => markRead(item.id));
      entry.appendChild(button);
    }
    notificationList.appendChild(entry);
  }
}

function notifyBrowser(item) {
  if (!("Notification" in window) || Notification.permission !== "granted") {
    return;
  }
  new Notification("Office Syndrome Monitor", { body: item.message });
}

async function refreshNotifications() {
  try {
    await fetch("/api/v1/device/status");
    const params = new URLSearchParams({ limit: "100" });
    if (initialized) params.set("after_id", String(lastNotificationId));
    const response = await fetch(`/api/v1/notifications?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "โหลดการแจ้งเตือนไม่สำเร็จ");

    if (initialized) {
      for (const item of data.items) notifyBrowser(item);
      knownNotifications = [...data.items, ...knownNotifications].slice(0, 100);
    } else {
      knownNotifications = data.items;
      initialized = true;
    }
    if (data.items.length) {
      lastNotificationId = Math.max(
        lastNotificationId,
        ...data.items.map((item) => item.id),
      );
    }
    unreadCount.textContent = data.unread_count;
    renderNotifications(knownNotifications);
    notificationMessage.textContent = knownNotifications.length
      ? ""
      : "ยังไม่มีการแจ้งเตือน";
  } catch (error) {
    notificationMessage.textContent = error.message;
  }
}

async function markRead(id) {
  try {
    const response = await fetch(`/api/v1/notifications/${id}/read`, {
      method: "POST",
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "อัปเดตสถานะไม่สำเร็จ");
    knownNotifications = knownNotifications.map((item) =>
      item.id === id ? { ...item, is_read: true } : item,
    );
    renderNotifications(knownNotifications);
    refreshNotifications();
  } catch (error) {
    notificationMessage.textContent = error.message;
  }
}

enableNotificationsButton.addEventListener("click", async () => {
  if (!("Notification" in window)) {
    notificationMessage.textContent = "เบราว์เซอร์นี้ไม่รองรับการแจ้งเตือน";
    return;
  }
  const permission = await Notification.requestPermission();
  notificationMessage.textContent =
    permission === "granted"
      ? "เปิดการแจ้งเตือนบนเบราว์เซอร์แล้ว"
      : "ยังไม่ได้รับอนุญาตให้แสดงการแจ้งเตือน";
});

refreshNotifications();
window.setInterval(refreshNotifications, 8000);
