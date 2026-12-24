const dashboardElements = {
  latestStatus: document.getElementById("latestStatus"),
  deviceStatus: document.getElementById("deviceStatus"),
  deviceLastSeen: document.getElementById("deviceLastSeen"),
  warningCount: document.getElementById("warningCount"),
  riskDuration: document.getElementById("riskDuration"),
  lastUpdated: document.getElementById("lastUpdated"),
  message: document.getElementById("dashboardMessage"),
  latestDevice: document.getElementById("latestDevice"),
  bodyStatus: document.getElementById("bodyStatus"),
  headAngle: document.getElementById("headAngle"),
  summaryDate: document.getElementById("summaryDate"),
};

function formatDuration(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;
  return minutes ? `${minutes} นาที ${remaining} วินาที` : `${remaining} วินาที`;
}

function formatTimestamp(value) {
  return value ? new Date(value).toLocaleString("th-TH") : "—";
}

async function loadDashboard() {
  try {
    const [summaryResponse, deviceResponse] = await Promise.all([
      fetch("/api/v1/dashboard"),
      fetch("/api/v1/device/status"),
    ]);
    if (!summaryResponse.ok || !deviceResponse.ok) {
      throw new Error("เซิร์ฟเวอร์ไม่สามารถโหลดข้อมูล Dashboard ได้");
    }
    const [summary, device] = await Promise.all([
      summaryResponse.json(),
      deviceResponse.json(),
    ]);

    dashboardElements.summaryDate.textContent = summary.date;
    dashboardElements.warningCount.textContent = summary.warning_count;
    dashboardElements.riskDuration.textContent = formatDuration(
      summary.risk_duration_seconds,
    );
    dashboardElements.lastUpdated.textContent = summary.last_updated
      ? `อัปเดต ${formatTimestamp(summary.last_updated)}`
      : "ยังไม่มีข้อมูลวันนี้";

    const latest = summary.latest_detection;
    dashboardElements.latestStatus.textContent = latest
      ? latest.posture_status
      : "ไม่มีข้อมูล";
    dashboardElements.latestDevice.textContent = latest?.device_id ?? "—";
    dashboardElements.bodyStatus.textContent = latest?.body_status ?? "—";
    dashboardElements.headAngle.textContent =
      latest?.head_angle === null || latest?.head_angle === undefined
        ? "ไม่มีข้อมูล"
        : `${Number(latest.head_angle).toFixed(1)}°`;
    dashboardElements.message.textContent = latest
      ? `ได้รับข้อมูล ${summary.detection_count} รายการในวันนี้`
      : "ยังไม่มีข้อมูลจากกล้องสำหรับวันนี้";

    const currentDevice = device.devices[0];
    dashboardElements.deviceStatus.textContent = currentDevice
      ? currentDevice.status
      : "ยังไม่พบอุปกรณ์";
    dashboardElements.deviceLastSeen.textContent = currentDevice?.last_seen
      ? `รับข้อมูลล่าสุด ${formatTimestamp(currentDevice.last_seen)}`
      : "";
  } catch (error) {
    dashboardElements.message.textContent = error.message;
    dashboardElements.deviceStatus.textContent = "ตรวจสอบไม่ได้";
  }
}

loadDashboard();
window.setInterval(loadDashboard, 10000);
