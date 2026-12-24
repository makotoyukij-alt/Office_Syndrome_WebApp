const cameraStatus = document.getElementById("cameraStatus");
const cameraLastSeen = document.getElementById("cameraLastSeen");
const deviceStatus = document.getElementById("deviceStatus");
const deviceLastSeen = document.getElementById("deviceLastSeen");
const cameraFeed = document.getElementById("cameraFeed");
const cameraPlaceholder = document.getElementById("cameraPlaceholder");
const cameraControlMessage = document.getElementById("cameraControlMessage");
const startButton = document.getElementById("startCamera");
const stopButton = document.getElementById("stopCamera");

async function refreshCameraStatus() {
  try {
    const [cameraResponse, deviceResponse] = await Promise.all([
      fetch("/api/v1/camera/status"),
      fetch("/api/v1/device/status"),
    ]);
    const camera = await cameraResponse.json();
    const deviceData = await deviceResponse.json();
    if (!cameraResponse.ok) {
      throw new Error(camera.error || "ตรวจสอบสตรีมกล้องไม่สำเร็จ");
    }
    if (!deviceResponse.ok) {
      throw new Error(deviceData.error || "ตรวจสอบอุปกรณ์ไม่สำเร็จ");
    }

    cameraStatus.textContent = camera.stream_online
      ? "กำลังรับภาพสดจาก camera.py"
      : camera.capture_status === "running"
        ? "โปรแกรมกล้องเริ่มแล้ว แต่ยังไม่ได้รับเฟรมภาพ"
        : "กล้องหยุดทำงาน";
    cameraFeed.hidden = !camera.stream_online;
    cameraPlaceholder.hidden = camera.stream_online;
    startButton.disabled = camera.capture_status === "running";
    stopButton.disabled = camera.capture_status !== "running";
    cameraLastSeen.textContent = camera.last_frame_at
      ? `รับภาพล่าสุด ${new Date(camera.last_frame_at).toLocaleString("th-TH")}`
      : "";

    const device = deviceData.devices[0];
    deviceStatus.textContent = device
      ? `${device.device_id}: ${device.status}`
      : "ยังไม่มีข้อมูลตรวจจับจากอุปกรณ์";
    deviceLastSeen.textContent = device?.last_seen
      ? `ข้อมูลท่านั่งล่าสุด ${new Date(device.last_seen).toLocaleString("th-TH")}`
      : "";
  } catch (error) {
    cameraStatus.textContent = error.message;
  }
}

async function controlCamera(action) {
  cameraControlMessage.textContent = action === "start"
    ? "กำลังเริ่มกล้อง…"
    : "กำลังหยุดกล้อง…";
  startButton.disabled = true;
  stopButton.disabled = true;
  try {
    const response = await fetch("/api/v1/camera/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "สั่งงานกล้องไม่สำเร็จ");
    }
    cameraControlMessage.textContent = action === "start"
      ? "ส่งคำสั่งเริ่มกล้องแล้ว"
      : "กล้องหยุดแล้ว เว็บยังทำงานต่อ";
    await refreshCameraStatus();
  } catch (error) {
    cameraControlMessage.textContent = error.message;
    await refreshCameraStatus();
  }
}

startButton.addEventListener("click", () => controlCamera("start"));
stopButton.addEventListener("click", () => controlCamera("stop"));
cameraFeed.addEventListener("error", () => {
  cameraStatus.textContent = "เชื่อมต่อภาพสดไม่ได้ กำลังรอเฟรมจาก camera.py";
});

refreshCameraStatus();
window.setInterval(refreshCameraStatus, 8000);
