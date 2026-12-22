const KEY_READER = "elibra_reader_data";
const CARDCODE_PREFIX = window.CARDCODE_PREFIX || "21000000";

function qs(name) {
    return new URLSearchParams(window.location.search).get(name) || "";
}
// Each message appears next to the step it is about: "cardStatus", "bookStatus" or "status".
function setStatus(msg, isLoading = false, where = "status") {
    for (const id of ["cardStatus", "bookStatus", "status"]) {
        const el = document.getElementById(id);
        el.innerText = id === where ? (msg || "") : "";
        el.classList.toggle("status-loading", id === where && isLoading);
    }
}

// Tick finished steps and show which buttons are ready.
function updateSteps() {
    const hasCard = Boolean(document.getElementById("card_barcode").value);
    const hasBook = Boolean(document.getElementById("barcode").value.trim());
    document.getElementById("stepCard").classList.toggle("done", hasCard);
    document.getElementById("stepBook").classList.toggle("done", hasBook);
    document.getElementById("barcodeClear").hidden = !hasBook;
    document.getElementById("btnIssue").classList.toggle("not-ready", !(hasCard && hasBook));
    document.getElementById("btnReturn").classList.toggle("not-ready", !hasBook);
}

function showReader(name, card) {
    document.getElementById("readerName").innerText = name || "Card saved";
    document.getElementById("readerCardcode").innerText = "Card " + card;
    document.getElementById("readerResult").hidden = false;
    document.getElementById("cardEntry").hidden = true;
}

function loadSavedReader() {
    try {
        const data = JSON.parse(localStorage.getItem(KEY_READER) || "null");
        if (!data || !data.card_barcode) return;
        document.getElementById("card_barcode").value = String(data.card_barcode);
        document.getElementById("reader_id").value = String(data.reader_id || "");
        showReader(data.name, data.card_barcode);
    } catch (e) {
        console.error("Error loading saved reader:", e);
    }
}

function clearReader() {
    try {
        localStorage.removeItem(KEY_READER);
    } catch (e) {
        console.warn("Could not clear localStorage:", e);
    }
    document.getElementById("reader_id").value = "";
    document.getElementById("card_barcode").value = "";
    document.getElementById("readerResult").hidden = true;
    document.getElementById("cardEntry").hidden = false;
    const input = document.getElementById("cardcodeSuffix");
    input.value = "";
    input.focus();
    setStatus("");
    updateSteps();
}

function clearBarcode() {
    document.getElementById("barcode").value = "";
    setStatus("");
    updateSteps();
}

let isSearchingReader = false;
let isSubmitting = false;

async function searchByCardcodeSuffix(suffix) {
    if (isSearchingReader) return;
    if (!suffix || suffix.length !== 5) {
        setStatus("Enter exactly 5 digits", false, "cardStatus");
        return;
    }

    const fullCardcode = CARDCODE_PREFIX + suffix;
    isSearchingReader = true;
    const input = document.getElementById("cardcodeSuffix");
    input.disabled = true;
    setStatus("Checking your card…", true, "cardStatus");

    try {
        const res = await fetch(`/api/readers/search-by-cardcode?cardcode=${encodeURIComponent(fullCardcode)}`);
        const data = await res.json();

        if (data.expired) {
            setStatus("This page is out of date. Reload it and enter the digits again.", false, "cardStatus");
        } else if (res.status === 429) {
            setStatus("Too many attempts. Please wait a few minutes.", false, "cardStatus");
        } else if (data.ok && data.result) {
            const item = data.result;
            const readerId = item.parentId;
            const fm = (item.fieldModels || []);
            const getByCode = (code) => {
                const f = fm.find(x => x.code === code);
                return f ? f.value : "";
            };

            const first = getByCode("FIRST_NAME");
            const last = getByCode("LAST_NAME");
            const card = getByCode("LIBRARY_CARD_BARCODE") || fullCardcode;
            const name = `${first || ""} ${last || ""}`.trim() || "Unknown";
            const readerData = {
                card_barcode: card,
                reader_id: String(readerId),
                name: name
            };
            try {
                localStorage.setItem(KEY_READER, JSON.stringify(readerData));
            } catch (e) {
                console.warn("Could not save to localStorage:", e);
            }
            document.getElementById("card_barcode").value = String(card);
            document.getElementById("reader_id").value = String(readerId);
            showReader(name, card);

            setStatus("");
        } else {
            setStatus("❌ Reader not found. Check the digits on your card.", false, "cardStatus");
        }
    } catch (error) {
        setStatus("Search failed: " + (error.message || error), false, "cardStatus");
        console.error("Search error:", error);
    } finally {
        isSearchingReader = false;
        input.disabled = false;
        updateSteps();
    }
}

function submitAction(action) {
    if (isSubmitting) return;

    const barcode = (document.getElementById("barcode").value || "").trim();
    const cardBarcode = (document.getElementById("card_barcode").value || "").trim();

    if (!barcode) {
        setStatus("Scan the book or type its barcode first", false, "bookStatus");
        document.getElementById("stepBook").scrollIntoView({ block: "center" });
        return;
    }
    if (action === "issue" && !cardBarcode) {
        setStatus("Enter the last 5 digits of your card first", false, "cardStatus");
        document.getElementById("cardcodeSuffix").focus();
        return;
    }

    isSubmitting = true;
    const btnIssue = document.getElementById("btnIssue");
    const btnReturn = document.getElementById("btnReturn");
    btnIssue.disabled = true;
    btnReturn.disabled = true;
    btnIssue.classList.add("loading");
    btnReturn.classList.add("loading");

    if (action === "issue") {
        setStatus("Issuing the book… this can take up to a minute", true);
    } else {
        setStatus("Sending the return request…", true);
    }

    document.getElementById("action").value = action;
    document.getElementById("deskForm").submit();
}

document.addEventListener("DOMContentLoaded", () => {
    const cardcodeInput = document.getElementById("cardcodeSuffix");
    cardcodeInput.addEventListener("input", (e) => {
        e.target.value = e.target.value.replace(/[^0-9]/g, "").slice(0, 5);
        if (e.target.value.length === 5) {
            searchByCardcodeSuffix(e.target.value);
        } else {
            document.getElementById("card_barcode").value = "";
            document.getElementById("reader_id").value = "";
            updateSteps();
        }
    });
    cardcodeInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && e.target.value.length === 5) {
            e.preventDefault();
            searchByCardcodeSuffix(e.target.value);
        }
    });

    const b = qs("barcode");
    if (b) document.getElementById("barcode").value = b;
    document.getElementById("barcode").addEventListener("input", updateSteps);
    // Enter in a field must not submit the form with the default action.
    document.getElementById("deskForm").addEventListener("submit", (e) => e.preventDefault());
    // Coming back with the Back button: the buttons would still be disabled.
    window.addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });
    loadSavedReader();
    updateSteps();
    if (qs("expired")) setStatus("The page was out of date, so nothing was sent. Please try again.");

    let scanner = null;
    let cameraBusy = false;
    const barcodeInput = document.getElementById("barcode");
    const cameraBtn = document.getElementById("qr-camera-btn");
    const stopBtn = document.getElementById("qr-stop");
    const viewer = document.getElementById("qr-reader");
    const say = (msg) => setStatus(msg, false, "bookStatus");

    function extractBarcodeFromUrl(text) {
        try {
            if (text.includes("barcode=")) {
                const url = new URL(text);
                const barcode = url.searchParams.get("barcode");
                if (barcode) {
                    return barcode;
                }
            }
            return text;
        } catch (e) {
            if (text.includes("barcode=")) {
                const match = text.match(/[?&]barcode=([^&]*)/);
                if (match && match[1]) {
                    return decodeURIComponent(match[1]);
                }
            }
            return text;
        }
    }

    function showCamera(on) {
        cameraBtn.hidden = on;
        viewer.hidden = stopBtn.hidden = !on;
    }

    async function closeCamera() {
        const active = scanner;
        scanner = null;
        showCamera(false);
        if (!active) return;
        try {
            await active.stop();
            active.clear();
        } catch (e) {
            console.warn("Could not stop the camera:", e);
        }
    }

    function cameraProblem(err) {
        const text = String((err && (err.name + " " + err.message)) || err);
        if (/NotAllowed|Permission/i.test(text)) return "Allow camera access in the browser settings, or type the barcode.";
        if (/NotFound|No camera/i.test(text)) return "No camera found. Type the barcode instead.";
        if (/NotReadable|TrackStart/i.test(text)) return "The camera is in use by another app. Close it and try again.";
        return "The camera did not start. Type the barcode instead.";
    }

    async function openCamera() {
        if (typeof Html5Qrcode === "undefined") {
            say("The scanner did not load. Check your connection, or type the barcode.");
            return;
        }
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            say(window.isSecureContext
                ? "This browser cannot use the camera. Type the barcode instead."
                : "The camera works only at https://library.coventry.edu.kz/scan");
            return;
        }
        say("");
        showCamera(true);
        scanner = new Html5Qrcode("qr-reader");
        try {
            await scanner.start(
                { facingMode: "environment" },
                { fps: 10, qrbox: (w, h) => { const side = Math.floor(Math.min(w, h) * 0.7); return { width: side, height: side }; } },
                (decodedText) => {
                    if (!scanner) return; // the same code is often read several times
                    barcodeInput.value = extractBarcodeFromUrl(decodedText);
                    closeCamera();
                    updateSteps();
                    say("Book scanned");
                    document.getElementById("stepDo").scrollIntoView({ block: "center" });
                },
                () => {}
            );
        } catch (err) {
            console.warn("Camera error:", err);
            scanner = null;
            showCamera(false);
            say(cameraProblem(err));
        }
    }

    // Ignore taps while the camera is still starting or stopping.
    const once = (action) => async () => {
        if (cameraBusy) return;
        cameraBusy = true;
        try {
            await action();
        } finally {
            cameraBusy = false;
        }
    };
    cameraBtn.addEventListener("click", once(openCamera));
    stopBtn.addEventListener("click", once(closeCamera));
});
