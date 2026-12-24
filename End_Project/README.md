# Posture Guard

โปรแกรมตรวจจับท่านั่งผ่านกล้องเว็บแคม ใช้ MediaPipe วิเคราะห์แนวกระดูกสันหลัง ศีรษะ และไหล่ พร้อมแสดงเส้นตรวจจับบนภาพ ระบบจับเวลาและบันทึกช่วงที่นั่งผิดไว้ได้ โดยไม่จำเป็นต้องเปิด LINE; หากตั้งค่า LINE เพิ่มเติม โปรแกรมจะส่งการแจ้งเตือนไปยังบัญชีที่จับคู่กับเครื่อง

โปรแกรมเว็บและ runtime กล้องรวมอยู่ใน [Office_Syndrome_WebApp](./Office_Syndrome_WebApp/README.md) แล้ว หากต้องการเปิดเว็บกับกล้องพร้อมกัน ให้รัน `python main.py` จากโฟลเดอร์นั้น

## ความสามารถ

- แสดงโครงกระดูกและ landmark ที่ MediaPipe ตรวจจับได้ พร้อมเส้นแนวสันหลังและไหล่
- แยกสีเส้นติดตาม: สีฟ้าสำหรับโครงร่าง, สีเขียวเมื่อแนวหลังปกติ, สีส้มเมื่อเริ่มเสี่ยง และสีแดงเมื่อจุดนั้นควรปรับ
- แสดงกรอบใบหน้าและจำนวนใบหน้าที่เห็น โดยทำงานแยกจากการประเมินท่าทาง
- วิเคราะห์หลังค่อม คอยื่น และไหล่เอียง เมื่อ landmark สำคัญมองเห็นได้ชัดพอ
- เลือกโหมดอัตโนมัติ: ใช้ Full mode เมื่อเห็นศีรษะ ไหล่ และสะโพกชัดพอ; หากไม่เห็นสะโพกจะ fallback เป็น Upper-only โดยไม่เปลี่ยน landmark หลัก
- แสดงข้อความเตือนบนภาพและส่งเสียง Beep หลังท่าผิดต่อเนื่อง 3 วินาที
- จับเวลา บันทึกช่วงท่าผิด และสรุปสถิติไว้ใน `posture_history.json`
- ส่งข้อความแจ้งเตือนผ่าน LINE เมื่อท่าผิดต่อเนื่องครบ 10 วินาที (หากเปิด LINE)
- ส่งภาพพร้อม LINE ได้เมื่อกำหนด public HTTPS URL สำหรับภาพ
- เปิดหน้าต่าง LINE Setup แสดง QR และรหัสจับคู่ เมื่อเปิดใช้ LINE

เวลาจับและสถิติทำงานเบื้องหลัง ไม่แสดงตัวเลขเวลาในภาพกล้อง หน้าต่างกล้องแสดงภาพกับเส้นตรวจจับ และแสดงข้อความเตือนเฉพาะเวลาท่าผิด

## โครงสร้างไฟล์

| ไฟล์ | หน้าที่ |
| --- | --- |
| `Office_Syndrome_WebApp/posture_capture/main.py` | จุดเริ่มโปรแกรม เปิดบริการ LINE เมื่อกำหนดค่า แล้วเริ่มระบบกล้อง |
| `Office_Syndrome_WebApp/posture_capture/camera.py` | อ่านภาพ วิเคราะห์และทำ landmark smoothing แจ้งเตือน และบันทึกสถิติ |
| `Office_Syndrome_WebApp/posture_capture/person_counter.py` | ตรวจจับใบหน้าด้านหน้า/ด้านข้างและนับจำนวนที่เห็นในภาพ |
| `Office_Syndrome_WebApp/posture_capture/line_chat.py` | รับการแจ้งเตือนจากกล้อง จัดการ LINE webhook การจับคู่ และการส่งข้อความ/ภาพ |
| `README.md` | คู่มือการติดตั้ง ตั้งค่า และใช้งาน |

ไฟล์โมเดล MediaPipe จะถูกดาวน์โหลดเมื่อรันครั้งแรก หากยังไม่มีในเครื่อง ส่วน `posture_history.json` และฐานข้อมูลการจับคู่ LINE เป็นข้อมูลที่โปรแกรมสร้างหรือปรับปรุงระหว่างใช้งาน การนับคนใช้ใบหน้าที่ตรวจพบ จึงอาจไม่นับคนที่หันหลังหรือถูกบังใบหน้า

## การทำงานโดยรวม

```text
กล้อง
  -> posture_capture/camera.py: ตรวจจับ landmark, ทำ smoothing และประเมินท่าทาง
  -> posture_capture/person_counter.py: นับใบหน้าที่เห็นในภาพ
  -> แสดงเส้นตรวจจับ / เตือนบนภาพ / ส่งเสียง Beep
  -> บันทึกเวลาและประวัติ
  -> (ถ้าเปิด LINE) POST /notify
  -> posture_capture/line_chat.py
  -> LINE Messaging API
  -> บัญชี LINE ที่จับคู่กับเครื่อง
```

## ติดตั้งและเริ่มใช้งานบน Windows

ต้องใช้ Python ที่ MediaPipe รองรับ และมีกล้องเว็บแคม โดยติดตั้งแพ็กเกจใน virtual environment:

```powershell
cd C:\End_Project\Office_Syndrome_WebApp
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m posture_capture.main
```

เมื่อเปิดใช้ครั้งแรก โปรแกรมอาจดาวน์โหลดไฟล์โมเดลจากอินเทอร์เน็ต รอจนดาวน์โหลดเสร็จแล้วจึงเริ่มตรวจจับ หากไม่มี `LINE_ACCESS_TOKEN` ระบบกล้องยังทำงานได้โดยไม่เปิด LINE

### ควบคุมระหว่างใช้งาน

- กด `Q` หรือ `Esc` เพื่อออกจากโปรแกรม
- กด `R` เพื่อรีเซ็ตตัวจับเวลาและสถิติของ session ปัจจุบัน ประวัติที่บันทึกไปแล้วจะไม่ถูกลบ
- จัดกล้องให้เห็นศีรษะและไหล่ชัดเจน หากเห็นสะโพกด้วยจะใช้ Full mode ตรวจแนวหลังและคอ หากไม่เห็นสะโพกจะใช้ Upper-only mode ตรวจมุมคอแทน ระบบจะข้ามการประเมินเมื่อไม่เห็นหูและไหล่ชัดพอ

## ตั้งค่าและใช้งาน LINE (ทางเลือก)

ติดตั้งแพ็กเกจเพิ่มเติม แล้วกำหนดค่าจาก LINE Developers ใน PowerShell ก่อนเริ่มโปรแกรม:

```powershell
python -m pip install flask requests
$env:LINE_ACCESS_TOKEN = "<Channel access token>"
$env:LINE_CHANNEL_SECRET = "<Channel secret>"
$env:LINE_ADD_FRIEND_URL = "https://lin.ee/y4FLrji"
python -m posture_capture.main
```

`LINE_ACCESS_TOKEN` จำเป็นสำหรับเปิดบริการ LINE ส่วน `LINE_CHANNEL_SECRET` ใช้ตรวจสอบ webhook จาก LINE ควรเก็บค่าเหล่านี้เป็นความลับ และห้ามใส่ token จริงลงใน README หรือ commit ขึ้น Git

### จับคู่บัญชี LINE

1. ตั้งค่า webhook ใน LINE Developers ให้ชี้ไปยัง `https://<โดเมนสาธารณะ>/webhook` และเปิดใช้งาน webhook
2. เปิดโปรแกรมด้วย `python -m posture_capture.main` เมื่อกำหนด `LINE_ACCESS_TOKEN` แล้ว หน้าต่าง LINE Setup จะแสดง QR เพิ่มเพื่อนและรหัสจับคู่
3. สแกน QR เพื่อเพิ่มเพื่อนบอท แล้วส่งรหัส 6 หลักจากหน้าต่าง LINE Setup ไปในแชตกับบอท
4. เมื่อได้รับคำตอบว่าจับคู่สำเร็จ บัญชีนั้นจะได้รับการแจ้งเตือนจากเครื่อง

รหัสจับคู่มีอายุเริ่มต้น 10 นาที และเปลี่ยนเมื่อหมดอายุ เครื่องรองรับบัญชีที่จับคู่ครั้งละหนึ่งบัญชี หากต้องการเปลี่ยนบัญชี ให้ส่ง `ยกเลิกการจับคู่` จากบัญชีที่ผูกอยู่ก่อน แล้วจับคู่บัญชีใหม่

คำสั่งในแชตบอท:

- `สรุปวันนี้`, `สรุปการนั่ง` หรือ `ข้อมูลการนั่ง` — ดูสรุปของวันนี้ตามเวลาไทย (ใช้ได้กับบัญชีที่จับคู่แล้ว)
- `ยกเลิกการจับคู่` — ยกเลิกการเชื่อมบัญชีปัจจุบันกับเครื่อง

Webhook ต้องเข้าถึงเครื่องผ่าน HTTPS เช่นใช้ HTTPS reverse proxy หรือ tunnel ที่เชื่อถือได้ โดยให้ Flask รับการเชื่อมต่อในเครื่องที่ `127.0.0.1` ตามค่าเริ่มต้น อย่าเปิด Flask development server สู่อินเทอร์เน็ตโดยตรง

## การแจ้งเตือนและตัวจับเวลา

- **หน้าจอและเสียง:** เมื่อท่าผิดต่อเนื่องครบ 3 วินาที จะแสดงจุดเสี่ยงบนภาพและเล่น Beep หนึ่งครั้งต่อหนึ่งช่วงท่าผิด
- **Terminal และ LINE:** เมื่อท่าผิดต่อเนื่องครบ 10 วินาที จะแจ้งเฉพาะจุดที่ผิด พร้อมค่าที่วัดและเกณฑ์อ้างอิง หากส่ง LINE ล้มเหลวจะลองใหม่หลัง 30 วินาที; cooldown 300 วินาทีเริ่มหลังส่งสำเร็จ
- **การบันทึก:** เมื่อกลับมานั่งถูกหรือระบบไม่พบผู้ใช้ จะปิดช่วงท่าผิดและบันทึกเวลาเริ่ม/จบ ประวัติเก็บใน `posture_history.json`
- **ภาพใน LINE:** เป็นตัวเลือก ต้องตั้ง `LINE_PUBLIC_BASE_URL` เป็น HTTPS URL ที่ LINE เข้าถึงได้ หากไม่ตั้ง จะส่งเป็นข้อความเท่านั้น

ค่าปรับกล้อง ความไวในการตรวจจับ และเวลาแจ้งเตือนทั้งหมดรวมไว้ที่บล็อก `USER CONFIGURATION` ช่วงต้นของ `Office_Syndrome_WebApp/posture_capture/camera.py` แก้ค่าได้จากจุดเดียว:

| ค่า | ค่าเริ่มต้น | ความหมาย |
| --- | ---: | --- |
| `SPINE_ANGLE_GOOD` | 170° | มุมหลังต่ำกว่านี้จะถือว่าท่าผิดใน Full mode |
| `SPINE_ANGLE_WARN` | 140° | ต่ำกว่านี้ถือว่าหลังค่อมชัดเจนและแสดงสีแดง |
| `HEAD_FORWARD_THRESH` | 0.06 | ระยะที่ใช้ตรวจจับศีรษะยื่น |
| `UPPER_ONLY_NECK_ANGLE_THRESH` | 20° | มุมคอจากแนวดิ่งที่ใช้เตือนในโหมดครึ่งตัว |
| `SHOULDER_TILT_THRESH` | 20° | มุมไหล่เอียงเกินค่านี้จะถือว่าท่าผิด |
| `MIN_LANDMARK_VISIBILITY` | 0.5 | ความมั่นใจขั้นต่ำของจุดหู ไหล่ และสะโพก |
| `POSE_INFERENCE_INTERVAL` | 2 เฟรม | ตรวจจับ pose ทุกกี่เฟรม; ลดเป็น 1 เพื่ออัปเดตถี่ขึ้นแต่ใช้ทรัพยากรเพิ่ม |
| `BAD_DURATION_TRIGGER` | 3 วินาที | เวลาก่อนเตือนบนภาพและ Beep |
| `LINE_ALERT_DURATION_TRIGGER` | 10 วินาที | เวลาก่อนเตือนใน terminal และ LINE |
| `LINE_ALERT_COOLDOWN_SEC` | 300 วินาที | ช่วงพักก่อนส่ง LINE ซ้ำ |
| `LINE_ALERT_RETRY_SEC` | 30 วินาที | เว้นระยะลองส่งอีกครั้งเมื่อ LINE ส่งไม่สำเร็จ |

ปรับเกณฑ์ในหัวข้อ `POSTURE DETECTION THRESHOLDS` ของ `posture_capture/camera.py` ตามสภาพกล้องและผู้ใช้ ตำแหน่ง landmark ถูกกรองแบบ EMA เพื่อช่วยลดการสั่น แต่ยังตอบสนองต่อการเคลื่อนไหวจริง การวัดเป็นการประมาณจากภาพ ไม่ใช่อุปกรณ์ทางการแพทย์

## ตั้งค่ากล้องและบริการ

กำหนดตัวแปรก่อนรันโปรแกรมได้ ตัวอย่าง PowerShell:

```powershell
$env:CAMERA_INDEX = "0"
$env:CAMERA_WIDTH = "1280"
$env:CAMERA_HEIGHT = "720"
python -m posture_capture.main
```

ค่าความละเอียดเริ่มต้นคือ `1280x720` และระบบจำกัดไม่ให้เกินค่านี้ หากกล้องหรือเครื่องทำงานช้า ให้ลดลง เช่น `640x480` คุณภาพภาพจริงยังขึ้นอยู่กับความสามารถของกล้องและแสงในบริเวณใช้งาน

ตัวแปรที่ใช้บ่อย:

| ตัวแปร | ค่าเริ่มต้น / การใช้งาน |
| --- | --- |
| `CAMERA_INDEX` | `0`; หมายเลขกล้องที่ต้องการใช้ |
| `CAMERA_WIDTH`, `CAMERA_HEIGHT` | `1280`, `720`; ความละเอียดภาพ สูงสุด `1280x720` |
| `LINE_CHAT_HOST` | `http://127.0.0.1:5000`; URL ของบริการ LINE ที่กล้องเรียก |
| `LINE_CHAT_BIND_HOST` | `127.0.0.1`; ที่อยู่ที่ Flask ใช้รับการเชื่อมต่อในเครื่อง |
| `LINE_ADD_FRIEND_URL` | `https://lin.ee/y4FLrji`; ลิงก์สร้าง QR เพิ่มเพื่อน |
| `LINE_PUBLIC_BASE_URL` | ไม่กำหนด; HTTPS URL สำหรับให้ LINE ดึงภาพแจ้งเตือน |
| `LINE_TARGET_ID` | ไม่จำเป็นเมื่อจับคู่บัญชีแล้ว ใช้เป็นปลายทางสำรองแบบเดิม |
| `LINE_PAIRING_DB` | `line_pairing.sqlite3`; ฐานข้อมูลบัญชีที่จับคู่ |
| `LINE_PAIRING_CODE_TTL` | `600`; อายุรหัสจับคู่เป็นวินาที (อย่างน้อย 60 วินาที) |
| `POSTURE_HISTORY_FILE` | `posture_capture/posture_history.json`; ตำแหน่งไฟล์ประวัติ |
| `HAND_LANDMARKER_MODEL` | `posture_capture/hand_landmarker.task`; ตำแหน่งโมเดลตรวจจับมือ |

`posture_capture/main.py` สร้าง `LINE_NOTIFY_TOKEN` และ `LINE_IMAGE_TOKEN` แบบสุ่มให้อัตโนมัติเมื่อเริ่มด้วย `python -m posture_capture.main` ไม่ต้องกำหนดเองในกรณีใช้งานแบบนี้ หากแยก `camera.py` และ `line_chat.py` ไปรันคนละ process ต้องกำหนด token เดียวกันให้ทั้งสองฝั่ง

## ใช้งานบน Raspberry Pi

ใช้ Raspberry Pi OS 64-bit ใน desktop session เนื่องจากโปรแกรมแสดงหน้าต่าง OpenCV แนะนำกล้อง USB UVC:

```bash
sudo apt update
sudo apt install -y python3-venv libgl1 libglib2.0-0
cd ~/End_Project/Office_Syndrome_WebApp
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

หากต้องการเปิด LINE ให้ติดตั้ง `flask` และ `requests` แล้วกำหนดตัวแปร LINE ตามหัวข้อด้านบน รุ่น MediaPipe ที่ติดตั้งได้อาจขึ้นกับเวอร์ชัน Python และสถาปัตยกรรมของเครื่อง

## อัปเดตโปรเจกต์ขึ้น GitHub

คำสั่งตัวอย่างสำหรับ repository ที่ตั้ง remote ชื่อ `origin` และใช้ branch `main`:

1. ตรวจ branch และไฟล์ที่จะส่งก่อน:

   ```powershell
   git status
   git remote -v
   ```

2. เพิ่มเฉพาะไฟล์ที่ต้องการส่ง แล้วตรวจรายการอีกครั้ง:

   ```powershell
   git add README.md
   git status
   ```

3. บันทึกเป็น commit และ push:

   ```powershell
   git commit -m "Update project documentation"
   git push origin main
   ```

หากแก้ไฟล์อื่นด้วย ให้เพิ่มชื่อไฟล์ที่ต้องการ เช่น `git add README.md Office_Syndrome_WebApp/posture_capture/camera.py` แล้วตรวจ `git status` ทุกครั้งก่อน commit อย่าใช้ `git add .` โดยไม่ตรวจรายการไฟล์ เพราะอาจเผลอเพิ่ม token, ไฟล์ฐานข้อมูล, ประวัติผู้ใช้, ภาพส่วนตัว, cache หรือไฟล์โมเดลขนาดใหญ่เข้า Git

### ถ้า Git แจ้งว่า remote มีการเปลี่ยนแปลงใหม่

ก่อนดึงการเปลี่ยนแปลง ให้ commit งานของตัวเองหรือสำรอง branch ไว้ก่อน:

```powershell
git status
git branch backup/before-sync
git fetch origin
git pull --rebase origin main
```

ถ้ามี conflict ให้เปิดแต่ละไฟล์ แก้ส่วนที่มี `<<<<<<<`, `=======` และ `>>>>>>>` ให้เหลือเนื้อหาที่ถูกต้อง จากนั้นบันทึกและทำต่อ:

```powershell
git add <ไฟล์ที่แก้แล้ว>
git rebase --continue
```

หากต้องการยกเลิก rebase ที่กำลังทำอยู่และกลับไปสถานะก่อนเริ่ม:

```powershell
git rebase --abort
```

เมื่อ rebase เสร็จแล้ว ให้ตรวจ `git status` และทดสอบโปรแกรมก่อน `git push origin main` อย่าใช้ `git push --force` หรือ `git reset --hard` เพื่อแก้ปัญหาโดยไม่เข้าใจผลกระทบ เพราะอาจทำให้ commit หรือไฟล์งานหายได้

## ความปลอดภัย

- ห้าม commit `LINE_ACCESS_TOKEN`, `LINE_CHANNEL_SECRET` หรือ token ลับอื่นลง repository
- อย่าเปิด Flask development server (`LINE_CHAT_BIND_HOST=0.0.0.0`) สู่อินเทอร์เน็ตโดยตรง
- LINE webhook ต้องตรวจลายเซ็นด้วย `LINE_CHANNEL_SECRET` และควรเข้าถึงผ่าน HTTPS
- ตรวจ `git status` ก่อน commit และตรวจรายชื่อไฟล์ก่อน push ทุกครั้ง
