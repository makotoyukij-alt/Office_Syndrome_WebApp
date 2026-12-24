const historyForm = document.getElementById("historyFilters");
const historyDate = document.getElementById("historyDate");
const historyEventType = document.getElementById("historyEventType");
const historyRows = document.getElementById("historyRows");
const historyMessage = document.getElementById("historyMessage");

function bangkokDate() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Bangkok",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

function addCell(row, value) {
  const cell = document.createElement("td");
  cell.textContent = value;
  row.appendChild(cell);
}

async function loadHistory(event) {
  if (event) event.preventDefault();
  historyMessage.textContent = "กำลังโหลดประวัติ…";
  const params = new URLSearchParams({
    date: historyDate.value,
    event_type: historyEventType.value,
  });

  try {
    const response = await fetch(`/api/v1/history?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "โหลดประวัติไม่สำเร็จ");

    historyRows.replaceChildren();
    for (const item of data.items) {
      const row = document.createElement("tr");
      addCell(row, new Date(item.timestamp).toLocaleString("th-TH"));
      addCell(row, item.device_id);
      addCell(row, item.posture_status);
      addCell(row, item.body_status);
      addCell(row, item.head_angle === null ? "—" : `${item.head_angle}°`);
      addCell(row, `${item.risk_duration} วินาที`);
      historyRows.appendChild(row);
    }
    historyMessage.textContent = data.count
      ? `พบ ${data.count} รายการ`
      : "ไม่พบข้อมูลตามตัวกรอง";
  } catch (error) {
    historyMessage.textContent = error.message;
  }
}

historyDate.value = bangkokDate();
historyForm.addEventListener("submit", loadHistory);
loadHistory();
