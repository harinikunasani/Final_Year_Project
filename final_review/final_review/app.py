from flask import Flask, render_template, request, jsonify, send_file
from ultralytics import YOLO
import easyocr
import cv2
import os
import pandas as pd
from datetime import datetime
import uuid
import re
from flask import Response
camera = None
camera_running = False
last_saved_serials = set()
latest_camera_messages = []
app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = os.path.join("static", "outputs")
EXCEL_FILE = "bus_log.xlsx"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

# Load YOLO model
model = YOLO("model/best.pt")
reader = easyocr.Reader(['en'], gpu=False)

# ---------------- CLEAN BUS NUMBER ----------------
def clean_bus_number(text):
    text = text.upper().strip()
    text = re.sub(r'[^A-Z0-9]', '', text)  # remove special characters
    return text

def save_to_excel(bus_numbers, source):

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    current_time = now.strftime("%H:%M:%S")

    # Create file if not exists
    if not os.path.exists(EXCEL_FILE):
        with pd.ExcelWriter(EXCEL_FILE, engine='openpyxl') as writer:
            pd.DataFrame(columns=["Date", "Bus_Serial_Number", "Login_Time", "Source"]).to_excel(writer, sheet_name="Login", index=False)
            pd.DataFrame(columns=["Date", "Bus_Serial_Number", "Logout_Time", "Source"]).to_excel(writer, sheet_name="Logout", index=False)

    # Read both sheets
    login_df = pd.read_excel(EXCEL_FILE, sheet_name="Login")
    logout_df = pd.read_excel(EXCEL_FILE, sheet_name="Logout")

    # Convert to string to avoid datatype error
    login_df = login_df.astype(str)
    logout_df = logout_df.astype(str)

    messages = []

    for bus in bus_numbers:

        bus = clean_bus_number(bus)

        # Check if already logged in today
        already_login = login_df[
            (login_df["Date"] == today) &
            (login_df["Bus_Serial_Number"] == bus)
        ]

        already_logout = logout_df[
            (logout_df["Date"] == today) &
            (logout_df["Bus_Serial_Number"] == bus)
        ]

        if already_login.empty:
            # FIRST TIME → LOGIN
            new_row = {
                "Date": today,
                "Bus_Serial_Number": bus,
                "Login_Time": current_time,
                "Source": source
            }
            login_df = pd.concat([login_df, pd.DataFrame([new_row])], ignore_index=True)
            messages.append(f"{bus} → LOGIN")

        elif already_logout.empty:
            # SECOND TIME → LOGOUT
            new_row = {
                "Date": today,
                "Bus_Serial_Number": bus,
                "Logout_Time": current_time,
                "Source": source
            }
            logout_df = pd.concat([logout_df, pd.DataFrame([new_row])], ignore_index=True)
            messages.append(f"{bus} → LOGOUT")

        else:
            # THIRD TIME → IGNORE
            messages.append(f"{bus} → Already Completed")

    # Save both sheets back
    with pd.ExcelWriter(EXCEL_FILE, engine='openpyxl', mode='w') as writer:
        login_df.to_excel(writer, sheet_name="Login", index=False)
        logout_df.to_excel(writer, sheet_name="Logout", index=False)

    return messages


# ---------------- OCR ----------------
def extract_text(image, boxes):
    texts = []

    for box in boxes:
        x1, y1, x2, y2 = map(int, box)

        # ---- Add padding to avoid cutting digits ----
        pad = 10
        x1 = max(0, x1 - pad)
        y1 = max(0, y1 - pad)
        x2 = min(image.shape[1], x2 + pad)
        y2 = min(image.shape[0], y2 + pad)

        crop = image[y1:y2, x1:x2]

        if crop.size == 0:
            continue

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)

        # Resize bigger for better OCR
        gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)

        # ---- Use adaptive threshold (better than fixed) ----
        thresh = cv2.adaptiveThreshold(
            gray, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            11, 2
        )

        result = reader.readtext(thresh)

        combined_text = ""

        for r in result:
            text = r[1]
            conf = r[2]

            print("OCR Raw:", text, "Confidence:", conf)

            if conf > 0.3:
                combined_text += text

        # Clean non-digits
        cleaned = re.sub(r'[^0-9]', '', combined_text)

        if len(cleaned) >= 2:
            texts.append(cleaned)

    return texts

# ---------------- VIDEO PROCESSING ----------------
def process_video(video_path):

    cap = cv2.VideoCapture(video_path)

    filename = "output_" + str(uuid.uuid4()) + ".mp4"
    output_path = os.path.join(OUTPUT_FOLDER, filename)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    fps = int(cap.get(cv2.CAP_PROP_FPS))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    out = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

    frame_id = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        results = model.predict(frame, conf=0.3)
        result = results[0]

        annotated = result.plot()

        # Run OCR every 20 frames (avoid heavy processing)
        if frame_id % 20 == 0:

            boxes = []

            for box, cls, conf in zip(
                result.boxes.xyxy.cpu().numpy(),
                result.boxes.cls.cpu().numpy(),
                result.boxes.conf.cpu().numpy()
            ):
                class_name = model.names[int(cls)].lower()

                if class_name in ["bus_serial_number", "bus number"] and conf > 0.4:
                    boxes.append(box)

            texts = extract_text(frame, boxes)
            save_to_excel(texts, "Video")

        out.write(annotated)
        frame_id += 1

    cap.release()
    out.release()

    return filename
# ---------------- LIVE CAMERA ----------------
def generate_frames():
    global camera_running, camera, last_saved_serials

    while camera_running and camera is not None:

        success, frame = camera.read()
        if not success:
            break

        results = model.predict(frame, conf=0.3)
        result = results[0]
        annotated = result.plot()

        boxes = []

        for box, cls, conf in zip(
            result.boxes.xyxy.cpu().numpy(),
            result.boxes.cls.cpu().numpy(),
            result.boxes.conf.cpu().numpy()
        ):
            class_name = model.names[int(cls)].lower()

            if class_name in ["bus_serial_number", "bus number"] and conf > 0.4:
                boxes.append(box)

        texts = extract_text(frame, boxes)

        new_serials = []
        for t in texts:
            if t not in last_saved_serials:
                new_serials.append(t)
                last_saved_serials.add(t)
        if new_serials:
            messages = save_to_excel(new_serials, "Camera")
            global latest_camera_messages
            latest_camera_messages = messages

        ret, buffer = cv2.imencode('.jpg', annotated)
        frame_bytes = buffer.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

    # 🔥 EXTRA SAFETY
    if camera is not None:
        camera.release()

# ---------------- PREDICT ROUTE ----------------
@app.route("/predict", methods=["POST"])
def predict():

    file_type = request.form["type"]

    # 🔹 IMAGE
    if file_type == "Image":

        file = request.files["file"]
        filename = str(uuid.uuid4()) + "_" + file.filename
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        file.save(filepath)

        image = cv2.imread(filepath)

        results = model.predict(image, conf=0.3)
        result = results[0]

        annotated = result.plot()

        boxes = []
        bus_detected = 0
        serial_detected = 0

        for box, cls, conf in zip(
            result.boxes.xyxy.cpu().numpy(),
            result.boxes.cls.cpu().numpy(),
            result.boxes.conf.cpu().numpy()
        ):
            class_name = model.names[int(cls)].lower()

            if class_name == "bus" and conf > 0.4:
                bus_detected += 1

            if class_name in ["bus_serial_number", "bus number"] and conf > 0.4:
                boxes.append(box)
                serial_detected += 1

        texts = extract_text(image, boxes)
        messages = save_to_excel(texts, "Image")

        summary_message = f"Buses Detected: {bus_detected} | Serial Numbers Detected: {serial_detected}"

        output_name = "output_" + filename
        output_path = os.path.join(OUTPUT_FOLDER, output_name)
        cv2.imwrite(output_path, annotated)

        return jsonify({
            "type": "image",
            "file": output_name,
            "messages": messages,
            "summary": summary_message
        })

    # 🔹 VIDEO
    elif file_type == "Video":

        file = request.files["file"]
        filename = str(uuid.uuid4()) + "_" + file.filename
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        file.save(filepath)

        output_video = process_video(filepath)

        return jsonify({
            "type": "video",
            "file": output_video,
            "messages": ["Video processed successfully"]
        })
@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


@app.route("/start_camera")
def start_camera():
    global camera, camera_running, last_saved_serials

    last_saved_serials.clear()

    camera = cv2.VideoCapture(0)
    camera_running = True

    return "Camera Started"
@app.route("/stop_camera")
def stop_camera():
    global camera_running, camera

    camera_running = False

    if camera:
        camera.release()
        camera = None

    return "Camera Stopped"

@app.route("/camera_status")
def camera_status():
    global latest_camera_messages
    return jsonify({"messages": latest_camera_messages})
# ---------------- DOWNLOAD EXCEL ----------------
@app.route("/download", methods=["POST"])
def download():

    sheet_name = request.form.get("sheet")

    temp_file = "temp_download.xlsx"

    df = pd.read_excel(EXCEL_FILE, sheet_name=sheet_name)

    df.to_excel(temp_file, index=False)

    return send_file(temp_file, as_attachment=True)

@app.route("/view_sheet", methods=["POST"])
def view_sheet():

    sheet_name = request.form.get("sheet")

    df = pd.read_excel(EXCEL_FILE, sheet_name=sheet_name)

    # Convert dataframe to HTML table
    table_html = df.to_html(classes="table-style", index=False)

    return render_template("view_sheet.html",
                           table=table_html,
                           sheet_name=sheet_name)
@app.route("/download_sheet/<sheet_name>")
def download_sheet(sheet_name):

    temp_file = f"{sheet_name}_Sheet.xlsx"

    df = pd.read_excel(EXCEL_FILE, sheet_name=sheet_name)

    df.to_excel(temp_file, index=False)

    return send_file(temp_file, as_attachment=True)


@app.route("/")
def home():
    return render_template("index.html")


if __name__ == "__main__":
    app.run(debug=True)
