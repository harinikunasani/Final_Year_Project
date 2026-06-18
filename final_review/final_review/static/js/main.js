let selectedFile = null;
let selectedType = "";
let cameraInterval = null;

// ---------------- IMAGE ----------------
function triggerImage() {
    document.getElementById("imageInput").click();
}

document.getElementById("imageInput").addEventListener("change", function () {
    selectedFile = this.files[0];
    selectedType = "Image";
    alert("Image Selected Successfully");
});


// ---------------- VIDEO ----------------
function triggerVideo() {
    document.getElementById("videoInput").click();
}

document.getElementById("videoInput").addEventListener("change", function () {
    selectedFile = this.files[0];
    selectedType = "Video";
    alert("Video Selected Successfully");
});


// ---------------- CAMERA MODE ----------------
function enableCameraMode() {

    selectedFile = null;
    selectedType = "Camera";

    document.getElementById("cameraControls").classList.remove("hidden");

    // Initially show Start, hide Stop
    document.getElementById("startBtn").classList.remove("hidden");
    document.getElementById("stopBtn").classList.add("hidden");

    document.getElementById("resultSection").classList.add("hidden");
}


// ---------------- PREDICT BUTTON ----------------
function predict() {

    if (selectedType === "") {
        alert("Please select Image or Video first.");
        return;
    }

    if (selectedType === "Camera") {
        alert("Use Start Camera button.");
        return;
    }

    if (!selectedFile) {
        alert("Please choose a file first.");
        return;
    }

    document.getElementById("resultSection").classList.remove("hidden");
    document.getElementById("details").innerHTML =
        "<p>Processing... Please wait.</p>";
    document.getElementById("resetBtn").classList.remove("hidden");

    let formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("type", selectedType);

    fetch("/predict", {
        method: "POST",
        body: formData
    })
    .then(response => response.json())
    .then(data => {

        let container = document.getElementById("resultImage");

container.outerHTML = `<img id="resultImage" width="100%">`;
container = document.getElementById("resultImage");

        if (data.type === "image") {

            container.src =
                "/static/outputs/" + data.file + "?t=" + new Date().getTime();

        } 
        else if (data.type === "video") {

            container.outerHTML =
                `<video width="100%" controls>
                    <source src="/static/outputs/${data.file}">
                 </video>`;
        }

        let html = "";

        if (data.summary)
            html += `<h3 style="color:#00e6e6;">${data.summary}</h3>`;

        if (data.messages) {
            data.messages.forEach(msg => {

                let color = "#ffffff";

                if (msg.includes("LOGIN")) color = "#00ff99";
                else if (msg.includes("LOGOUT")) color = "#ffcc00";
                else if (msg.includes("Already")) color = "#ff4d4d";

                html += `<p style="color:${color}; font-weight:500;">${msg}</p>`;
            });
        }

        document.getElementById("details").innerHTML = html;
    })
    .catch(error => {
        document.getElementById("details").innerHTML =
            "<p style='color:red;'>Error occurred.</p>";
        console.error(error);
    });
}


// ---------------- CAMERA CONTROL ----------------
function startCamera() {

    fetch("/start_camera")
    .then(() => {

        document.getElementById("resultSection").classList.remove("hidden");

        let container = document.getElementById("resultImage");

        container.outerHTML =
            `<img id="resultImage" src="/video_feed?t=${new Date().getTime()}" width="100%">`;

        document.getElementById("details").innerHTML =
            "<p style='color:#00e6e6;'>Camera Running...</p>";

        document.getElementById("startBtn").classList.add("hidden");
        document.getElementById("stopBtn").classList.remove("hidden");

        // ✅ ADD THIS LINE HERE
        cameraInterval = setInterval(fetchCameraMessages, 1000);
    });
}

function stopCamera() {

    fetch("/stop_camera")
    .then(() => {

        if (cameraInterval) {
            clearInterval(cameraInterval);
            cameraInterval = null;
        }

        let img = document.getElementById("resultImage");
        if (img) img.src = "";

        document.getElementById("details").innerHTML =
            "<p style='color:#ff4d4d;'>Camera Stopped</p>";

        document.getElementById("startBtn").classList.remove("hidden");
        document.getElementById("stopBtn").classList.add("hidden");
    });
}


// ---------------- DOWNLOAD ----------------
function downloadExcel() {

    let sheet = document.getElementById("sheetSelect").value;

    let formData = new FormData();
    formData.append("sheet", sheet);

    fetch("/download", {
        method: "POST",
        body: formData
    })
    .then(response => response.blob())
    .then(blob => {

        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = sheet + "_Sheet.xlsx";
        document.body.appendChild(a);
        a.click();
        a.remove();
    });
}
function viewSheet() {

    let sheet = document.getElementById("sheetSelect").value;

    let form = document.createElement("form");
    form.method = "POST";
    form.action = "/view_sheet";

    let input = document.createElement("input");
    input.type = "hidden";
    input.name = "sheet";
    input.value = sheet;

    form.appendChild(input);
    document.body.appendChild(form);
    form.submit();
}
function resetPage() {

    selectedFile = null;
    selectedType = "";

    let img = document.getElementById("resultImage");
    if (img) img.src = "";

    document.getElementById("resultSection").classList.add("hidden");
    document.getElementById("cameraControls").classList.add("hidden");
    document.getElementById("resetBtn").classList.add("hidden");

    document.getElementById("details").innerHTML = "";
}
function fetchCameraMessages() {

    fetch("/camera_status")
    .then(res => res.json())
    .then(data => {

        if (!data.messages || data.messages.length === 0)
            return;

        let html = "";

        data.messages.forEach(msg => {

            let color = "#ffffff";

            if (msg.includes("LOGIN")) color = "#00ff99";
            else if (msg.includes("LOGOUT")) color = "#ffcc00";
            else if (msg.includes("Already")) color = "#ff4d4d";

            html += `<p style="color:${color}; font-weight:500;">${msg}</p>`;
        });

        document.getElementById("details").innerHTML = html;
    })
    .catch(err => console.log("Camera status error:", err));
}