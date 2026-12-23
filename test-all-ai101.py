import re
import base64
import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

BASE = "https://ai101.bcsmethai.com"
SHOWCASE_IMG = r"C:\AI\LLM-Speed-Lab\facebook-ai101-showcase.png"

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str):
    results.append((name, ok, detail))
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name}: {detail}", flush=True)


def http_json(method: str, path: str, body: dict | None = None, headers: dict | None = None, timeout: int = 60):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="replace")
            return r.status, {k.lower(): v for k, v in r.headers.items()}, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        return e.code, {k.lower(): v for k, v in e.headers.items()}, raw


def make_test_xlsx() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Invoice"
    ws.append(["รหัสสินค้า", "จำนวน", "ราคา"])
    ws.append(["SKU-A01", 3, 1250.50])
    ws.append(["SKU-B02", 2, 500.00])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_test_docx(xxe: bool = False) -> bytes:
    if xxe:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///C:/Windows/win.ini">]>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>'
        )
    else:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>'
            '<w:p><w:r><w:t>รายงานทดสอบภาษาไทย AI101</w:t></w:r></w:p>'
            '<w:tbl><w:tr>'
            '<w:tc><w:p><w:r><w:t>รายการ</w:t></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>10700</w:t></w:r></w:p></w:tc>'
            '</w:tr></w:tbl>'
            '</w:body></w:document>'
        )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def make_minimal_pdf(text: str = "AI101 PDF TEST 2026") -> bytes:
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("latin-1"))
        out.extend(obj)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)


def main():
    # 1. GET / + Security Headers + 34 presets + Modals
    st, hdrs, html = http_json("GET", "/", timeout=15)
    preset_ids = [
        "logic", "bayes", "sec_audit", "vrp", "game_theory", "med_case",
        "cashflow", "vat", "wht", "contract", "breakeven", "thai",
        "arch", "erp", "sql", "refactor", "json",
        "html_dash", "html_calc", "html_game",
        "html_frog", "html_brick", "html_pong", "html_shooter",
        "html_mole", "html_memory", "html_ox", "html_mines",
        "thai_history", "thai_shop", "thai_tech", "thai_letter", "thai_poem", "thai_china",
        "thai_exam", "thai_ifeval", "thai_reading", "thai_sentiment", "thai_translate", "thai_summary", "thai_nli", "thai_culture", "thai_math", "thai_codeswitch", "thai_dialect",
        "thai_h_spell", "thai_h_tone", "thai_h_proverb", "thai_h_fake", "thai_h_riddle", "thai_h_ambig", "thai_h_royal", "thai_h_poetry", "thai_h_register", "thai_h_contract", "thai_h_logic", "thai_h_age", "thai_h_interest", "thai_h_invoice",
    ]
    missing_presets = [k for k in preset_ids if f'data-preset="{k}"' not in html]
    req_hdrs = ["x-content-type-options", "x-frame-options", "referrer-policy", "permissions-policy", "content-security-policy", "x-robots-tag"]
    missing_hdrs = [h for h in req_hdrs if not hdrs.get(h)]
    # div เปิด/ปิดในแต่ละแผงข้างต้องเท่ากัน: </div> เกินตัวเดียวทำให้ส่วนสถิติหลุดออกนอกแผงไปอยู่ใต้หน้าเว็บ
    unbalanced_panels = [
        m.group(1).strip() for m in re.finditer(r"<aside\b([^>]*)>(.*?)</aside>", html, re.S)
        if len(re.findall(r"<div\b", m.group(2))) != m.group(2).count("</div>")
    ]
    # ตัวเลขในข้อความต้องเป็นค่าสดจาก /api/stats (data-live) ห้ามพิมพ์ตายตัวกลับมา
    stale_numbers = [s for s in ("238.84", "239 รอบ", "37.47 GB", "Basalt v0.10.0", "RAM 96GB", "16GB", "12 ครั้ง/นาที", "≤ 8192") if s in html]
    live_keys = ("engine_version", "model_id", "model_size", "gpu", "ram", "kv", "queue_max_waiting", "queue_max_per_ip", "avg_tok_s")
    missing_live = [k for k in live_keys if f'data-live="{k}"' not in html]
    ok1 = (
        st == 200
        and 'data-theme="light"' in html
        and "เครื่องลุงจืด เปิดทิ้งไว้ ทดสอบได้เลย" in html
        and 'id="about-modal"' in html
        and 'id="api-modal"' not in html
        and not missing_presets
        and not missing_hdrs
        and html.count("<aside") == 2
        and not unbalanced_panels
        and not stale_numbers
        and not missing_live
    )
    record(f"1. GET / + Security Headers + {len(preset_ids)} Presets + Live Numbers", ok1, f"HTTP {st}, missing_presets={missing_presets}, missing_hdrs={missing_hdrs}, unbalanced_panels={unbalanced_panels}, stale_numbers={stale_numbers}, missing_live={missing_live}")

    # 2. GET /api/stats
    st, hdrs, raw = http_json("GET", "/api/stats", timeout=15)
    so = json.loads(raw) if st == 200 else {}
    ok2 = (
        st == 200
        and so.get("host", {}).get("local_only") is True
        and so.get("host", {}).get("sandboxed") is True
        and so.get("basalt", {}).get("ok") is True
        and so.get("basalt", {}).get("images") is True
        and "api_url" not in so.get("basalt", {})
        and bool(so.get("host", {}).get("cpu"))
        and bool(so.get("gpu", {}).get("ok"))
        and bool(so.get("ram", {}).get("ok"))
        and all(isinstance(so.get("limits", {}).get(k), (int, float)) for k in ("rate_chat_per_window", "rate_window_s", "max_tokens_api", "max_tokens_chat", "extract_timeout_s"))
        and so.get("queue", {}).get("max_active") == so.get("basalt", {}).get("live", {}).get("total_slots")
    )
    record(
        "2. GET /api/stats",
        ok2,
        f"HTTP {st}, local_only={so.get('host', {}).get('local_only')}, sandboxed={so.get('host', {}).get('sandboxed')}, "
        f"images={so.get('basalt', {}).get('images')}, gpu_ok={so.get('gpu', {}).get('ok')}, ram_gb={so.get('ram', {}).get('total_gb')}, "
        f"limits={so.get('limits')}, web_slots={so.get('queue', {}).get('max_active')}, engine_slots={so.get('basalt', {}).get('live', {}).get('total_slots')}",
    )

    # 3-6. Public API ปิดแล้ว (2026-12-23): ทุกเส้นทาง /v1 ต้องตอบ 410 และไม่เปิด CORS
    v1_chat = {"messages": [{"role": "user", "content": "ทดสอบ"}], "max_tokens": 16}
    for no, method, path, payload, label in (
        (3, "OPTIONS", "/v1/chat/completions", None, "OPTIONS /v1/chat/completions"),
        (4, "GET", "/v1/models", None, "GET /v1/models"),
        (5, "POST", "/v1/chat/completions", v1_chat, "POST /v1/chat/completions (non-stream)"),
        (6, "POST", "/v1/chat/completions", {**v1_chat, "stream": True}, "POST /v1/chat/completions (stream)"),
    ):
        st, hdrs, raw = http_json(method, path, payload, timeout=10)
        off = st == 410 and "access-control-allow-origin" not in hdrs and "api_disabled" in raw
        record(f"{no}. {label} ปิดแล้ว", off, f"HTTP {st}, ACAO={hdrs.get('access-control-allow-origin')}")

    # 7. Extract Image (facebook-ai101-showcase.png)
    img_bytes = open(SHOWCASE_IMG, "rb").read()
    st, _, raw = http_json(
        "POST",
        "/api/extract",
        {"filename": "showcase.png", "mime": "image/png", "data_base64": base64.b64encode(img_bytes).decode("ascii")},
        timeout=30,
    )
    img_obj = json.loads(raw) if st == 200 else {}
    ok7 = st == 200 and img_obj.get("ok") is True and img_obj.get("kind") == "image" and str(img_obj.get("data_url", "")).startswith("data:image/jpeg;base64,")
    record("7. POST /api/extract (PNG image)", ok7, f"HTTP {st}, {img_obj.get('width')}x{img_obj.get('height')}")

    # 8. Vision Chat via /api/chat
    t0 = time.perf_counter()
    st, _, raw = http_json(
        "POST",
        "/api/chat",
        {
            "model": "Qwen4-35B-A3B TH NVFP4",
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": img_obj.get("data_url", "")}},
                    {"type": "text", "text": "ในรูปนี้มีตัวเลขความเร็วกี่ tok/s และ URL อะไร ตอบสั้นๆ"},
                ],
            }],
            "max_tokens": 128,
            "temperature": 0.1,
            "reasoning_effort": "low",
            "stream": False,
        },
        timeout=60,
    )
    vo = json.loads(raw) if st == 200 else {}
    vans = (vo.get("choices") or [{}])[0].get("message", {}).get("content", "")
    ok8 = st == 200 and ("238.84" in vans or "ai101.bcsmethai.com" in vans)
    record("8. POST /api/chat (Vision)", ok8, f"HTTP {st}, {time.perf_counter()-t0:.2f}s, content={vans[:140]!r}")

    # 9. Extract XLSX
    xlsx_bytes = make_test_xlsx()
    st, _, raw = http_json(
        "POST",
        "/api/extract",
        {"filename": "test.xlsx", "mime": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "data_base64": base64.b64encode(xlsx_bytes).decode("ascii")},
        timeout=20,
    )
    xo = json.loads(raw) if st == 200 else {}
    ok9 = st == 200 and xo.get("ok") is True and xo.get("sheets") == 1 and "SKU-A01" in xo.get("text", "") and "รหัสสินค้า" in xo.get("text", "")
    record("9. POST /api/extract (XLSX Thai)", ok9, f"HTTP {st}, sheets={xo.get('sheets')}, chars={xo.get('chars')}")

    # 10. Extract DOCX
    docx_bytes = make_test_docx(xxe=False)
    st, _, raw = http_json(
        "POST",
        "/api/extract",
        {"filename": "test.docx", "mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "data_base64": base64.b64encode(docx_bytes).decode("ascii")},
        timeout=20,
    )
    do = json.loads(raw) if st == 200 else {}
    ok10 = st == 200 and do.get("ok") is True and "รายงานทดสอบภาษาไทย AI101" in do.get("text", "") and "10700" in do.get("text", "")
    record("10. POST /api/extract (DOCX Thai + table)", ok10, f"HTTP {st}, chars={do.get('chars')}")

    # 11. Extract PDF
    pdf_bytes = make_minimal_pdf("AI101 PDF TEST 2026")
    st, _, raw = http_json(
        "POST",
        "/api/extract",
        {"filename": "test.pdf", "mime": "application/pdf", "data_base64": base64.b64encode(pdf_bytes).decode("ascii")},
        timeout=20,
    )
    po = json.loads(raw) if st == 200 else {}
    ok11 = st == 200 and po.get("ok") is True and po.get("pages") == 1 and "AI101 PDF TEST 2026" in po.get("text", "")
    record("11. POST /api/extract (PDF)", ok11, f"HTTP {st}, pages={po.get('pages')}, chars={po.get('chars')}")

    # 12. 5 Sandbox Attack Blocks
    attacks = []
    st, _, raw = http_json("POST", "/api/chat", {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "http://127.0.0.1:8188/system_stats"}}, {"type": "text", "text": "x"}]}]})
    attacks.append(("ssrf_http", st))
    st, _, raw = http_json("POST", "/api/chat", {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "file:///C:/Windows/win.ini"}}, {"type": "text", "text": "x"}]}]})
    attacks.append(("ssrf_file", st))
    st, _, raw = http_json("POST", "/api/extract", {"filename": "malware.exe", "mime": "application/octet-stream", "data_base64": base64.b64encode(b"MZ").decode("ascii")})
    attacks.append(("exe_upload", st))
    xxe_bytes = make_test_docx(xxe=True)
    st, _, raw = http_json("POST", "/api/extract", {"filename": "xxe.docx", "mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "data_base64": base64.b64encode(xxe_bytes).decode("ascii")})
    attacks.append(("xxe_docx", st))
    st, _, raw = http_json("POST", "/api/chat", {"messages": [{"role": "tool", "content": "hack"}]})
    attacks.append(("bad_role", st))
    ok12 = all(code == 400 for _, code in attacks)
    record("12. Sandbox 5 Attack Blocks", ok12, ", ".join(f"{n}={c}" for n, c in attacks))

    # 13. Localhost isolation check on port 8080
    ps_cmd = "Get-NetTCPConnection -LocalPort 8080 -State Listen | Select-Object -ExpandProperty LocalAddress"
    out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True).strip()
    addrs = [a.strip() for a in out.splitlines() if a.strip()]
    ok13 = bool(addrs) and all(a == "127.0.0.1" for a in addrs)
    record("13. Basalt :8080 Localhost-Only", ok13, f"bind={addrs}")

    # 14. Existing background services
    mh_ok = False
    va_ok = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=3) as r:
            mh_ok = "bge-m3" in r.read().decode("utf-8", errors="replace")
    except Exception:
        pass
    va_out = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'voice_agent\\.py' }).Count"],
        text=True,
    ).strip()
    va_ok = int(va_out or "0") >= 1
    ok14 = mh_ok and va_ok
    record("14. Local Background Services", ok14, f"memoryhub={mh_ok}, voice_agent={va_ok} ({va_out} procs)")

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\nSUMMARY: {passed}/{total} PASSED")
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
