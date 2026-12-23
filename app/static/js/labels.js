// Book labels: QR code + Code 128 barcode + number, 56 per A4 sheet.
// Everything is drawn in the browser, so the server needs no imaging libraries.
(() => {
    "use strict";

    // ---------- QR code (ISO 18004, byte mode, error correction M) ----------
    const ECC_LEN = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26];
    const BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16];
    const MAX_VERSION = 20;

    function rawModules(ver) {
        let n = (16 * ver + 128) * ver + 64;
        if (ver >= 2) {
            const align = Math.floor(ver / 7) + 2;
            n -= (25 * align - 10) * align - 55;
            if (ver >= 7) n -= 36;
        }
        return n;
    }

    const dataCodewords = (ver) => Math.floor(rawModules(ver) / 8) - ECC_LEN[ver] * BLOCKS[ver];

    function gfMul(x, y) {
        let z = 0;
        for (let i = 7; i >= 0; i--) {
            z = (z << 1) ^ ((z >>> 7) * 0x11d);
            z ^= ((y >>> i) & 1) * x;
        }
        return z;
    }

    function rsDivisor(degree) {
        const out = new Array(degree).fill(0);
        out[degree - 1] = 1;
        let root = 1;
        for (let i = 0; i < degree; i++) {
            for (let j = 0; j < degree; j++) {
                out[j] = gfMul(out[j], root);
                if (j + 1 < degree) out[j] ^= out[j + 1];
            }
            root = gfMul(root, 2);
        }
        return out;
    }

    function rsRemainder(data, divisor) {
        const out = divisor.map(() => 0);
        for (const b of data) {
            const factor = b ^ out.shift();
            out.push(0);
            divisor.forEach((c, i) => { out[i] ^= gfMul(c, factor); });
        }
        return out;
    }

    function encodeData(text) {
        const bytes = [...new TextEncoder().encode(text)];
        let ver = 1;
        const countBits = () => (ver < 10 ? 8 : 16);
        while (4 + countBits() + bytes.length * 8 > dataCodewords(ver) * 8) {
            if (++ver > MAX_VERSION) throw new Error("This text is too long for a QR code.");
        }
        const bits = [];
        const put = (value, len) => { for (let i = len - 1; i >= 0; i--) bits.push((value >>> i) & 1); };
        put(4, 4);
        put(bytes.length, countBits());
        bytes.forEach((b) => put(b, 8));
        const capacity = dataCodewords(ver) * 8;
        put(0, Math.min(4, capacity - bits.length));
        put(0, (8 - (bits.length % 8)) % 8);
        for (let pad = 0xec; bits.length < capacity; pad ^= 0xec ^ 0x11) put(pad, 8);
        const data = [];
        for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(""), 2));

        // Split into blocks, add error correction, interleave.
        const total = Math.floor(rawModules(ver) / 8);
        const eccLen = ECC_LEN[ver], count = BLOCKS[ver];
        const shortBlocks = count - (total % count);
        const shortLen = Math.floor(total / count);
        const divisor = rsDivisor(eccLen);
        const blocks = [];
        for (let i = 0, k = 0; i < count; i++) {
            const part = data.slice(k, k + shortLen - eccLen + (i < shortBlocks ? 0 : 1));
            k += part.length;
            const ecc = rsRemainder(part, divisor);
            if (i < shortBlocks) part.push(0);
            blocks.push(part.concat(ecc));
        }
        const out = [];
        for (let i = 0; i < blocks[0].length; i++) {
            blocks.forEach((block, j) => { if (i !== shortLen - eccLen || j >= shortBlocks) out.push(block[i]); });
        }
        return { ver, codewords: out };
    }

    const MASKS = [
        (x, y) => (x + y) % 2 === 0,
        (x, y) => y % 2 === 0,
        (x) => x % 3 === 0,
        (x, y) => (x + y) % 3 === 0,
        (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
        (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
        (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
        (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
    ];

    function penalty(m) {
        const size = m.length;
        let score = 0, dark = 0;
        const lines = [];
        for (let i = 0; i < size; i++) {
            lines.push(m[i].map(Number).join(""), m.map((row) => Number(row[i])).join(""));
            dark += m[i].filter(Boolean).length;
        }
        for (const line of lines) {
            for (const run of line.match(/0{5,}|1{5,}/g) || []) score += run.length - 2;
            for (let i = 0; i + 11 <= size; i++) {
                const s = line.substr(i, 11);
                if (s === "10111010000" || s === "00001011101") score += 40;
            }
        }
        for (let y = 0; y + 1 < size; y++) {
            for (let x = 0; x + 1 < size; x++) {
                const c = m[y][x];
                if (c === m[y][x + 1] && c === m[y + 1][x] && c === m[y + 1][x + 1]) score += 3;
            }
        }
        return score + Math.floor(Math.abs((dark * 100) / (size * size) - 50) / 5) * 10;
    }

    function qrMatrix(text, forcedMask) {
        const { ver, codewords } = encodeData(text);
        const size = ver * 4 + 17;
        const m = Array.from({ length: size }, () => new Array(size).fill(false));
        const fixed = Array.from({ length: size }, () => new Array(size).fill(false));
        const set = (x, y, dark) => { m[y][x] = Boolean(dark); fixed[y][x] = true; };

        for (let i = 0; i < size; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
        for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]]) {
            for (let dy = -4; dy <= 4; dy++) {
                for (let dx = -4; dx <= 4; dx++) {
                    const x = cx + dx, y = cy + dy, d = Math.max(Math.abs(dx), Math.abs(dy));
                    if (x >= 0 && x < size && y >= 0 && y < size) set(x, y, d !== 2 && d !== 4);
                }
            }
        }
        if (ver > 1) {
            const n = Math.floor(ver / 7) + 2;
            const step = Math.ceil((ver * 4 + 4) / (n * 2 - 2)) * 2;
            const pos = [6];
            for (let p = size - 7; pos.length < n; p -= step) pos.splice(1, 0, p);
            pos.forEach((cx, i) => pos.forEach((cy, j) => {
                if ((i === 0 && j === 0) || (i === 0 && j === n - 1) || (i === n - 1 && j === 0)) return;
                for (let dy = -2; dy <= 2; dy++) {
                    for (let dx = -2; dx <= 2; dx++) set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
                }
            }));
        }
        if (ver >= 7) {
            let rem = ver;
            for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
            const bits = (ver << 12) | rem;
            for (let i = 0; i < 18; i++) {
                const a = size - 11 + (i % 3), b = Math.floor(i / 3), on = (bits >>> i) & 1;
                set(a, b, on);
                set(b, a, on);
            }
        }
        const drawFormat = (mask) => {
            let rem = mask;                       // level M is 00, so the data is the mask alone
            for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
            const bits = ((mask << 10) | rem) ^ 0x5412;
            const bit = (i) => (bits >>> i) & 1;
            for (let i = 0; i <= 5; i++) set(8, i, bit(i));
            set(8, 7, bit(6)); set(8, 8, bit(7)); set(7, 8, bit(8));
            for (let i = 9; i < 15; i++) set(14 - i, 8, bit(i));
            for (let i = 0; i < 8; i++) set(size - 1 - i, 8, bit(i));
            for (let i = 8; i < 15; i++) set(8, size - 15 + i, bit(i));
            set(8, size - 8, true);
        };
        drawFormat(0);

        let k = 0;
        for (let right = size - 1; right >= 1; right -= 2) {
            if (right === 6) right = 5;
            for (let v = 0; v < size; v++) {
                for (let j = 0; j < 2; j++) {
                    const x = right - j;
                    const y = ((right + 1) & 2) === 0 ? size - 1 - v : v;
                    if (!fixed[y][x] && k < codewords.length * 8) {
                        m[y][x] = Boolean((codewords[k >>> 3] >>> (7 - (k & 7))) & 1);
                        k++;
                    }
                }
            }
        }

        const flip = (mask) => {
            for (let y = 0; y < size; y++) {
                for (let x = 0; x < size; x++) if (!fixed[y][x] && MASKS[mask](x, y)) m[y][x] = !m[y][x];
            }
        };
        let best = 0, bestScore = Infinity;
        for (let mask = 0; mask < 8; mask++) {
            if (forcedMask !== undefined && mask !== forcedMask) continue;
            flip(mask); drawFormat(mask);
            const score = penalty(m);
            if (score < bestScore) { best = mask; bestScore = score; }
            flip(mask);
        }
        flip(best); drawFormat(best);
        return m;
    }

    // ---------- Code 128 ----------
    const C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 " +
        "122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 " +
        "322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 " +
        "132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 " +
        "332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 " +
        "142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 " +
        "212141 214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 " +
        "211214 211232 2331112").split(" ");

    function code128Widths(text) {
        const codes = [];
        const digits = /^\d{4,}$/.test(text);
        let rest = text;
        if (digits) {
            codes.push(105);                                         // start C: two digits per symbol
            while (rest.length >= 2) { codes.push(Number(rest.slice(0, 2))); rest = rest.slice(2); }
            if (rest) codes.push(100);                               // odd last digit: switch to B
        } else {
            codes.push(104);
        }
        for (const ch of rest) codes.push(ch.charCodeAt(0) - 32);
        codes.push(codes.reduce((sum, c, i) => sum + c * Math.max(i, 1), 0) % 103, 106);
        return codes.map((c) => C128[c]).join("");
    }

    // ---------- SVG ----------
    const qrPath = (m, border) => m.map((row, y) => {
        let d = "";
        for (let x = 0; x < row.length; x++) {
            if (!row[x]) continue;
            let end = x;
            while (row[end]) end++;
            d += `M${x + border} ${y + border}h${end - x}v1h${x - end}z`;
            x = end;
        }
        return d;
    }).join("");

    function qrSvg(text, border, mask) {
        const m = qrMatrix(text, mask), side = m.length + border * 2;
        return `<svg class="lb-qr" viewBox="0 0 ${side} ${side}" shape-rendering="crispEdges"><path d="${qrPath(m, border)}"/></svg>`;
    }

    function barSvg(text) {
        let x = 0, d = "";
        [...code128Widths(text)].forEach((w, i) => {
            if (i % 2 === 0) d += `M${x} 0h${w}v10h-${w}z`;
            x += Number(w);
        });
        return `<svg class="lb-bar" viewBox="0 0 ${x} 10" preserveAspectRatio="none" shape-rendering="crispEdges"><path d="${d}"/></svg>`;
    }

    // ---------- Labels ----------
    const SCAN_URL = "https://library.coventry.edu.kz/scan?barcode=";
    const PER_PAGE = 56;                                             // 7 x 8, as on the existing labels
    const VALID = /^[0-9A-Za-z._-]{1,20}$/;

    // Any of the 8 masks is valid. The scanner on /scan (html5-qrcode) reads mask 5 best for these
    // links: 1 miss in 1177 test codes, against 16 for the usual automatic choice and 603 for mask 4.
    const LABEL_MASK = 5;

    const labelHtml = (code) =>
        `<div class="lb">${qrSvg(SCAN_URL + encodeURIComponent(code), 2, LABEL_MASK)}${barSvg(code)}<div class="lb-text">${code}</div></div>`;
    const pageHtml = (codes) => `<div class="lb-page">${codes.map(labelHtml).join("")}</div>`;

    function parseCodes(text) {
        const seen = new Set(), bad = [];
        let repeated = 0;
        for (let token of text.split(/[\s,;]+/)) {
            const link = token.match(/[?&]barcode=([^&#]+)/);
            if (link) token = link[1];
            if (!token) continue;
            if (!VALID.test(token)) bad.push(token);
            else if (seen.has(token)) repeated++;
            else seen.add(token);
        }
        return { codes: [...seen], bad, repeated };
    }

    window.Labels = { qrMatrix, qrSvg, barSvg, parseCodes };         // for checks in the console
    if (!document.getElementById("labelCodes")) return;

    const $ = (id) => document.getElementById(id);
    const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
    let selected = [];

    function refresh() {
        const { codes, bad, repeated } = parseCodes($("labelCodes").value);
        const from = $("labelFrom").value.trim(), to = $("labelTo").value.trim();
        const start = from ? codes.indexOf(from) : 0;
        const end = to ? codes.indexOf(to) : codes.length - 1;
        let problem = "";
        if (codes.length && start < 0) problem = `${from} is not in the list.`;
        else if (codes.length && end < 0) problem = `${to} is not in the list.`;
        else if (codes.length && start > end) problem = "“From” comes after “to” in the list.";
        selected = problem ? [] : codes.slice(start, end + 1);

        const notes = [];
        if (selected.length) notes.push(`${plural(selected.length, "label")}, ${plural(Math.ceil(selected.length / PER_PAGE), "A4 page")}.`);
        if (problem) notes.push(problem);
        if (repeated) notes.push(`${plural(repeated, "repeat")} removed.`);
        if (bad.length) notes.push(`Skipped, not a barcode: ${bad.slice(0, 5).join(", ")}${bad.length > 5 ? "…" : ""}`);
        $("labelStatus").textContent = notes.join(" ") || "Add barcodes to see the labels.";
        $("labelPrint").disabled = !selected.length;
        $("labelPreview").innerHTML = selected.length ? pageHtml(selected.slice(0, PER_PAGE)) : "";
        $("labelPreviewCard").hidden = !selected.length;
    }

    let timer;
    const refreshSoon = () => { clearTimeout(timer); timer = setTimeout(refresh, 250); };
    ["labelCodes", "labelFrom", "labelTo"].forEach((id) => $(id).addEventListener("input", refreshSoon));

    $("labelFile").addEventListener("change", async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        $("labelStatus").textContent = "Reading the file…";
        const body = new FormData();
        body.append("file", file);
        try {
            const res = await fetch("/admin/labels/barcodes", { method: "POST", body });
            const data = await res.json();
            if (!data.ok) throw new Error(data.error);
            $("labelCodes").value = data.barcodes.join("\n");
            $("labelFrom").value = $("labelTo").value = "";
            refresh();
        } catch (err) {
            $("labelStatus").textContent = err.message || "Could not read the file.";
        }
        e.target.value = "";
    });

    // The sheet sits directly in <body>, so printing can hide everything else. Also works for Ctrl+P.
    const sheet = document.createElement("div");
    sheet.id = "printSheet";
    document.body.appendChild(sheet);
    window.addEventListener("beforeprint", () => {
        clearTimeout(timer);
        refresh();
        const pages = [];
        for (let i = 0; i < selected.length; i += PER_PAGE) pages.push(pageHtml(selected.slice(i, i + PER_PAGE)));
        sheet.innerHTML = pages.join("");
    });
    window.addEventListener("afterprint", () => { sheet.innerHTML = ""; });
    $("labelPrint").addEventListener("click", () => window.print());

    // ---------- QR for any link ----------
    function refreshLink() {
        const text = $("linkText").value.trim();
        $("linkPreview").innerHTML = "";
        $("linkSave").disabled = true;
        $("linkStatus").textContent = "";
        if (!text) return;
        try {
            $("linkPreview").innerHTML = qrSvg(text, 4);
            $("linkSave").disabled = false;
        } catch (err) {
            $("linkStatus").textContent = err.message;
        }
    }
    $("linkText").addEventListener("input", refreshLink);
    $("linkForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const text = $("linkText").value.trim();
        if (!text) return;
        const m = qrMatrix(text), border = 4, side = m.length + border * 2, scale = Math.ceil(1000 / side);
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = side * scale;
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#000";
        m.forEach((row, y) => row.forEach((on, x) => { if (on) ctx.fillRect((x + border) * scale, (y + border) * scale, scale, scale); }));
        const a = document.createElement("a");
        a.href = canvas.toDataURL("image/png");
        a.download = "qr-code.png";
        a.click();
    });

    refresh();
    refreshLink();
})();
