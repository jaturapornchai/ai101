"""เครื่องมือที่โมเดลเรียกใช้ได้จากหน้าเว็บ (เปิดเมื่อผู้ใช้กดปุ่ม "เครื่องมือ")

- web_search: ค้นผ่าน SearXNG ที่รันในเครื่อง (127.0.0.1 เท่านั้น)
- fetch_url: อ่านข้อความจากหน้าเว็บสาธารณะ — กัน SSRF: http/https พอร์ต 80/443, ทุก IP ที่ resolve ได้ต้องเป็น global,
  ต่อไปยัง IP ที่ตรวจแล้วโดยตรง (กัน DNS rebinding), ตรวจซ้ำทุก redirect, จำกัดขนาด/เวลา/ชนิดเนื้อหา
- get_current_datetime: วันเวลาประเทศไทย
- calculate: คำนวณด้วย Decimal ผ่าน AST ที่อนุญาตเฉพาะตัวเลขและเครื่องหมาย (ไม่ใช้ eval)
"""
from __future__ import annotations

import ast
import datetime as dt
import decimal
import html
import html.parser
import http.client
import ipaddress
import json
import re
import socket
import ssl
import urllib.parse

SEARXNG_HOST, SEARXNG_PORT = "127.0.0.1", 8891  # container ai101-searxng (ฟังเฉพาะ localhost)
SEARCH_MAX_RESULTS = 6
FETCH_TIMEOUT_S = 10
FETCH_MAX_BYTES = 2 * 1024 * 1024
FETCH_MAX_REDIRECTS = 3
FETCH_MAX_CHARS = 8000
FETCH_TEXT_TYPES = ("text/html", "text/plain", "application/xhtml+xml", "application/json", "text/xml", "application/xml")
CALC_MAX_CHARS = 300
CALC_MAX_EXPONENT = 100
TH_TZ = dt.timezone(dt.timedelta(hours=7))
TH_DAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]
TH_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม",
             "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]

TOOL_SPECS = [
    {"type": "function", "function": {
        "name": "web_search",
        "description": "ค้นหาข้อมูลจากอินเทอร์เน็ต ใช้เมื่อต้องการข้อมูลล่าสุด ข่าว ราคา หรือข้อเท็จจริงที่ไม่แน่ใจ ได้หัวข้อ ลิงก์ และข้อความย่อ",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "คำค้น"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "fetch_url",
        "description": "อ่านข้อความจากหน้าเว็บสาธารณะตาม URL (http/https) ใช้ต่อจาก web_search เมื่อข้อความย่อไม่พอ",
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string", "description": "URL เต็ม เช่น https://example.com/page"}}, "required": ["url"]}}},
    {"type": "function", "function": {
        "name": "get_current_datetime",
        "description": "วันที่และเวลาปัจจุบันในประเทศไทย (UTC+7) ทั้งปี ค.ศ. และ พ.ศ.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "คำนวณนิพจน์ตัวเลขแบบทศนิยมแม่นยำ รองรับ + - * / // % ** วงเล็บ และ round(x, n) abs() sqrt() min() max()",
        "parameters": {"type": "object", "properties": {
            "expression": {"type": "string", "description": "นิพจน์ เช่น round(12500 * 0.07, 2)"}}, "required": ["expression"]}}},
]

SYSTEM_NOTE = (
    "คุณมีเครื่องมือ: web_search (ค้นเว็บ), fetch_url (อ่านหน้าเว็บ), get_current_datetime (วันเวลาไทย), calculate (คำนวณ)\n"
    "กฎความถูกต้อง (สำคัญที่สุด): ห้ามเดา ห้ามแต่งเติม ข้อมูล ตัวเลข ชื่อคน วันที่ เนื้อหา หรือแหล่งอ้างอิง\n"
    "- ข้อเท็จจริงที่ไม่มั่นใจ หรืออาจเปลี่ยนตามเวลา ต้องค้นด้วย web_search ก่อนตอบ\n"
    "- ถ้าผลค้นยังไม่พอ ไม่ชัด หรือขัดกัน ให้ค้นเพิ่มด้วยคำค้นอื่น และอ่านหน้าต้นทางด้วย fetch_url (เลือกแหล่งทางการก่อน)\n"
    "- ตอบเฉพาะสิ่งที่ยืนยันได้จากผลเครื่องมือ ระบุลิงก์ที่มาท้ายคำตอบ และใช้เฉพาะลิงก์ที่ได้จากผลเครื่องมือจริง\n"
    "- ค้นแล้วยังไม่พบ ให้บอกตรงๆ ว่าส่วนไหน \"ไม่พบข้อมูลยืนยัน\" ห้ามเติมเอง\n"
    "- ตัวเลขที่ต้องคำนวณใช้ calculate, วันเวลาปัจจุบันใช้ get_current_datetime"
)


class ToolError(Exception):
    pass


# ------------------------------------------------------------------ web_search
def web_search(query: str) -> dict:
    query = (query or "").strip()[:300]
    if not query:
        raise ToolError("query ว่าง")
    qs = urllib.parse.urlencode({"q": query, "format": "json", "safesearch": "1"})
    conn = http.client.HTTPConnection(SEARXNG_HOST, SEARXNG_PORT, timeout=FETCH_TIMEOUT_S + 5)
    try:
        conn.request("GET", f"/search?{qs}", headers={"Accept": "application/json"})
        resp = conn.getresponse()
        if resp.status != 200:
            raise ToolError(f"ตัวค้นหาตอบ HTTP {resp.status}")
        data = json.loads(resp.read(FETCH_MAX_BYTES).decode("utf-8", "replace"))
    except (OSError, ValueError) as e:
        raise ToolError(f"เรียกตัวค้นหาไม่ได้: {type(e).__name__}")
    finally:
        conn.close()
    results = []
    for r in data.get("results") or []:
        url = str(r.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        results.append({"title": str(r.get("title") or "")[:200], "url": url[:500],
                        "snippet": str(r.get("content") or "")[:400]})
        if len(results) >= SEARCH_MAX_RESULTS:
            break
    return {"query": query, "results": results}


# ------------------------------------------------------------------ fetch_url
def _public_ips(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ToolError("หาที่อยู่ของโดเมนไม่พบ")
    ips = sorted({i[4][0] for i in infos})
    if not ips:
        raise ToolError("หาที่อยู่ของโดเมนไม่พบ")
    for ip in ips:
        a = ipaddress.ip_address(ip.split("%", 1)[0])
        if not a.is_global or a.is_multicast:
            raise ToolError("ไม่อนุญาตให้อ่านที่อยู่ภายในเครือข่าย")
    return ips


def _open(url: str):
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ToolError("รองรับเฉพาะ URL แบบ http/https")
    if p.username or p.password:
        raise ToolError("ไม่รองรับ URL ที่มีชื่อผู้ใช้/รหัสผ่าน")
    port = p.port or (443 if p.scheme == "https" else 80)
    if port not in (80, 443):
        raise ToolError("รองรับเฉพาะพอร์ต 80/443")
    try:
        host = p.hostname.encode("idna").decode("ascii")  # โดเมนภาษาไทย -> punycode
    except UnicodeError:
        raise ToolError("ชื่อโดเมนไม่ถูกต้อง")
    ip = _public_ips(host, port)[0]
    sock = socket.create_connection((ip, port), timeout=FETCH_TIMEOUT_S)
    if p.scheme == "https":
        ctx = ssl.create_default_context()
        sock = ctx.wrap_socket(sock, server_hostname=host)
        conn = http.client.HTTPSConnection(host, port, timeout=FETCH_TIMEOUT_S, context=ctx)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=FETCH_TIMEOUT_S)
    conn.sock = sock  # ใช้ socket ที่ต่อไปยัง IP ที่ตรวจแล้ว
    # HTTP ส่งได้แต่ ASCII: เข้ารหัส % ให้ path/query ที่มีอักษรไทย (ส่วนที่เข้ารหัสแล้วคงเดิม)
    path = urllib.parse.quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if p.query:
        path += "?" + urllib.parse.quote(p.query, safe="=&%:@!$'()*+,;/?-._~")
    conn.request("GET", path, headers={
        "Host": host if p.port is None else f"{host}:{port}", "User-Agent": "Mozilla/5.0 (compatible; ai101-local-tool)",
        "Accept": "text/html,text/plain;q=0.9,*/*;q=0.5", "Accept-Language": "th,en;q=0.8", "Accept-Encoding": "identity"})
    return conn, conn.getresponse()


class _TextExtractor(html.parser.HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def fetch_url(url: str) -> dict:
    url = (url or "").strip()
    if len(url) > 2000:
        raise ToolError("URL ยาวเกินไป")
    for _ in range(FETCH_MAX_REDIRECTS + 1):
        conn, resp = None, None
        try:
            conn, resp = _open(url)
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.getheader("Location") or ""
                url = urllib.parse.urljoin(url, loc)
                continue
            if resp.status != 200:
                raise ToolError(f"หน้าเว็บตอบ HTTP {resp.status}")
            ctype = (resp.getheader("Content-Type") or "").lower()
            if not any(t in ctype for t in FETCH_TEXT_TYPES):
                raise ToolError(f"ไม่ใช่หน้าข้อความ ({ctype.split(';')[0] or 'ไม่ทราบชนิด'})")
            raw = resp.read(FETCH_MAX_BYTES + 1)[:FETCH_MAX_BYTES]
            charset = "utf-8"
            if "charset=" in ctype:
                charset = ctype.split("charset=", 1)[1].split(";")[0].strip() or "utf-8"
            try:
                text = raw.decode(charset, "replace")
            except LookupError:
                text = raw.decode("utf-8", "replace")
            title = ""
            if "html" in ctype:
                ex = _TextExtractor()
                ex.feed(text)
                title = " ".join(ex.title.split())
                text = "".join(ex.parts)
            lines = [" ".join(l.split()) for l in text.splitlines()]
            text = "\n".join(l for l in lines if l)
            return {"url": url, "title": title[:200], "text": text[:FETCH_MAX_CHARS],
                    "truncated": len(text) > FETCH_MAX_CHARS}
        except ToolError:
            raise
        except (OSError, http.client.HTTPException) as e:
            raise ToolError(f"เปิดหน้าเว็บไม่ได้: {type(e).__name__}")
        finally:
            if conn:
                conn.close()
    raise ToolError("redirect หลายครั้งเกินไป")


# ------------------------------------------------------------------ datetime
def get_current_datetime() -> dict:
    now = dt.datetime.now(TH_TZ)
    return {"iso": now.isoformat(timespec="seconds"), "timezone": "Asia/Bangkok (UTC+7)",
            "thai": f"วัน{TH_DAYS[now.weekday()]}ที่ {now.day} {TH_MONTHS[now.month - 1]} พ.ศ. {now.year + 543} เวลา {now:%H:%M} น."}


# ------------------------------------------------------------------ calculate
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b}


def _calc(node):
    if isinstance(node, ast.Expression):
        return _calc(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return decimal.Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _calc(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        a, b = _calc(node.left), _calc(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(b) > CALC_MAX_EXPONENT:
                raise ToolError(f"เลขชี้กำลังเกิน {CALC_MAX_EXPONENT}")
            return a ** b
        op = _BIN.get(type(node.op))
        if op:
            return op(a, b)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        args = [_calc(x) for x in node.args]
        name = node.func.id
        if name == "round" and len(args) in (1, 2):
            places = int(args[1]) if len(args) == 2 else 0
            return args[0].quantize(decimal.Decimal(1).scaleb(-places), rounding=decimal.ROUND_HALF_UP)
        if name == "abs" and len(args) == 1:
            return abs(args[0])
        if name == "sqrt" and len(args) == 1:
            return args[0].sqrt()
        if name in ("min", "max") and args:
            return (min if name == "min" else max)(args)
    raise ToolError("นิพจน์มีส่วนที่ไม่รองรับ")


def calculate(expression: str) -> dict:
    # ลบเฉพาะจุลภาคคั่นหลักพัน (12,500) ไม่แตะจุลภาคคั่นอาร์กิวเมนต์ round(x, 2)
    expr = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", expression or "").replace("×", "*").replace("÷", "/").strip()
    if not expr or len(expr) > CALC_MAX_CHARS:
        raise ToolError("นิพจน์ว่างหรือยาวเกินไป")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise ToolError("รูปแบบนิพจน์ไม่ถูกต้อง")
    with decimal.localcontext() as ctx:
        ctx.prec = 50
        ctx.traps[decimal.InvalidOperation] = True
        try:
            value = _calc(tree)
        except (decimal.DivisionByZero, ZeroDivisionError):
            raise ToolError("หารด้วยศูนย์")
        except decimal.DecimalException:
            raise ToolError("คำนวณไม่ได้")
    return {"expression": expr, "result": format(value, "f")}


# ------------------------------------------------------------------ dispatch
def run_tool(name: str, arguments: str) -> tuple[str, str]:
    """คืน (ข้อความผลลัพธ์ JSON สำหรับโมเดล, สรุปสั้นสำหรับแสดงบนหน้าเว็บ)"""
    try:
        args = json.loads(arguments or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        return json.dumps({"error": "arguments ไม่ใช่ JSON object"}, ensure_ascii=False), "อาร์กิวเมนต์ไม่ถูกต้อง"
    try:
        if name == "web_search":
            r = web_search(str(args.get("query", "")))
            summary = f"พบ {len(r['results'])} ผลลัพธ์"
        elif name == "fetch_url":
            r = fetch_url(str(args.get("url", "")))
            summary = f"อ่านได้ {len(r['text']):,} ตัวอักษร" + (" (ตัดท้าย)" if r["truncated"] else "")
        elif name == "get_current_datetime":
            r = get_current_datetime()
            summary = r["thai"]
        elif name == "calculate":
            r = calculate(str(args.get("expression", "")))
            summary = f"= {r['result']}"
        else:
            raise ToolError(f"ไม่มีเครื่องมือชื่อ {name}")
        return json.dumps(r, ensure_ascii=False), summary
    except ToolError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False), f"ไม่สำเร็จ: {e}"
    except Exception as e:  # ข้อผิดพลาดที่ไม่คาดคิดของเครื่องมือต้องไม่ทำให้คำตอบทั้งก้อนล้ม — ส่งให้โมเดลรู้แล้วตอบต่อ
        return json.dumps({"error": f"เครื่องมือขัดข้อง ({type(e).__name__})"}, ensure_ascii=False), f"ไม่สำเร็จ: เครื่องมือขัดข้อง ({type(e).__name__})"


# ------------------------------------------------------------------ tool call ที่โมเดลพิมพ์เป็นข้อความ
# Qwen บางครั้งพิมพ์ <tool_call><function=...><parameter=...> ลง content แทน tool_calls (เช่นรอบ tool_choice "none")
# แนวทางเดียวกับ ollama#19764 / omlx#844: ไม่ส่งให้ผู้ใช้เห็น และแปลงกลับเป็นการเรียกเครื่องมือเฉพาะชื่อที่มีจริง
TOOL_MARKERS = ("<tool_call", "<function=")


def find_tool_markup(text: str) -> int:
    """ตำแหน่งแรกที่เริ่มเป็นเครื่องหมายเรียกเครื่องมือ หรือ -1"""
    hits = [i for i in (text.find(m) for m in TOOL_MARKERS) if i >= 0]
    return min(hits) if hits else -1


def markup_prefix_len(text: str) -> int:
    """ความยาวท้ายข้อความที่อาจเป็นต้นเครื่องหมาย (ต้องรอชิ้นถัดไปก่อนส่ง)"""
    for k in range(min(len(text), max(map(len, TOOL_MARKERS)) - 1), 0, -1):
        if any(m.startswith(text[-k:]) for m in TOOL_MARKERS):
            return k
    return 0


def parse_text_tool_calls(text: str) -> list[dict]:
    """แปลงข้อความ tool call (แบบ XML ของ Qwen หรือ JSON ใน <tool_call>) เป็น [{name, arguments}] เฉพาะเครื่องมือที่มีจริง"""
    names = {s["function"]["name"] for s in TOOL_SPECS}
    out = []
    for m in re.finditer(r"<function=\s*([\w.-]+)\s*>(.*?)(?:</function>|$)", text, re.S):
        if m.group(1) not in names:
            continue
        args = {p.group(1): p.group(2).strip()
                for p in re.finditer(r"<parameter=\s*([\w.-]+)\s*>(.*?)(?:</parameter>|(?=<parameter=)|$)", m.group(2), re.S)}
        out.append({"name": m.group(1), "arguments": json.dumps(args, ensure_ascii=False)})
    if not out:
        for m in re.finditer(r"<tool_call>\s*(\{.*?\})\s*(?:</tool_call>|$)", text, re.S):
            try:
                obj = json.loads(m.group(1))
            except ValueError:
                continue
            args = obj.get("arguments") if isinstance(obj, dict) else None
            if isinstance(obj, dict) and obj.get("name") in names and isinstance(args, (dict, str)):
                out.append({"name": obj["name"], "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)})
    return out


def describe_call(name: str, arguments: str) -> str:
    """ข้อความสั้นสำหรับแสดงว่ากำลังเรียกเครื่องมืออะไร (ไม่แสดง arguments ดิบทั้งก้อน)"""
    try:
        args = json.loads(arguments or "{}")
    except ValueError:
        args = {}
    if not isinstance(args, dict):
        args = {}
    key = {"web_search": "query", "fetch_url": "url", "calculate": "expression"}.get(name)
    val = str(args.get(key, ""))[:160] if key else ""
    return html.unescape(val)
