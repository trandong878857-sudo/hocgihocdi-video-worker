from __future__ import annotations
import base64, json, os, re, sys
from pathlib import Path
from typing import Any
import requests
from google.oauth2 import service_account
from googleapiclient.discovery import build

DOC_ID = os.getenv("GOOGLE_DOC_ID", "1qY8Zo6xGrCIMHIKKYeoJpGNDVuexjPYt_wEJM48EsEk")
SCOPES = ["https://www.googleapis.com/auth/documents"]
PURPLE = {"foregroundColor": {"color": {"rgbColor": {"red": 0.404, "green": 0.306, "blue": 0.655}}}}


def credentials():
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw and os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON_B64"):
        raw = base64.b64decode(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON_B64"]).decode()
    if not raw:
        raise RuntimeError("Thiếu GOOGLE_SERVICE_ACCOUNT_JSON hoặc GOOGLE_SERVICE_ACCOUNT_JSON_B64")
    return service_account.Credentials.from_service_account_info(json.loads(raw), scopes=SCOPES)


def flatten(content):
    out = []
    def walk(items):
        for el in items or []:
            if "paragraph" in el:
                for run in el["paragraph"].get("elements", []):
                    tr = run.get("textRun")
                    if tr: out.append((run["startIndex"], run["endIndex"], tr["content"]))
            elif "table" in el:
                for row in el["table"].get("tableRows", []):
                    for cell in row.get("tableCells", []): walk(cell.get("content"))
            elif "tableOfContents" in el: walk(el["tableOfContents"].get("content"))
    walk(content)
    return out


def text_of(runs): return "".join(x[2] for x in runs)


def parse_blocks(text: str) -> list[dict[str, Any]]:
    ids = list(re.finditer(r"(?:Question_ID|Question ID)\s*:\s*([^\n*|]+)", text, re.I))
    blocks = []
    for i, m in enumerate(ids):
        chunk = text[m.start(): ids[i+1].start() if i + 1 < len(ids) else len(text)]
        status = re.search(r"\[(\d+_[A-Z_]+)\]", chunk)
        if not status: continue
        qid = m.group(1).strip()
        bm = re.search(r"(?:Mã Base Module|Mã BM|BM)\s*[^:]*:\s*\[?([A-Z0-9_-]+)", chunk, re.I)
        tts = re.findall(r"(?:TTS|Lời thoại)[^:]*:\s*(.*?)(?=\n|$)", chunk, re.I)
        visuals = re.findall(r"(?:Đồ họa|Visual)[^:]*:\s*(.*?)(?=\n|$)", chunk, re.I)
        # Fallback for the project's table template: each timing row is visual, rough narration, TTS.
        if len(tts) < 3 or len(visuals) < 3:
            rows = []
            marks = list(re.finditer(r"(?:00\s*-\s*05s|05\s*-\s*35s|35\s*-\s*50s)[^\n]*", chunk, re.I))
            for k, mark in enumerate(marks[:3]):
                row = chunk[mark.end(): marks[k + 1].start() if k + 1 < len(marks) else len(chunk)]
                lines = [re.sub(r"\s+", " ", x).strip(" *") for x in row.splitlines() if x.strip()]
                if len(lines) >= 3: rows.append((lines[0], lines[-1]))
            if len(rows) == 3:
                visuals = [x[0] for x in rows]
                tts = [x[1] for x in rows]
        if len(tts) >= 3 and len(visuals) >= 3:
            blocks.append({"question_id": qid, "bm_code": bm.group(1) if bm else "BM_xxx", "status": f"[{status.group(1)}]", "beats": [{"visual": visuals[j], "tts": tts[j]} for j in range(3)]})
    return blocks


def get_doc(service): return service.documents().get(documentId=DOC_ID).execute()


def upload(path: str, qid: str) -> str | None:
    endpoint = os.getenv("OUTPUT_ENDPOINT_URL")
    if not endpoint: return None
    headers = {}
    if os.getenv("OUTPUT_ENDPOINT_TOKEN"): headers["Authorization"] = "Bearer " + os.environ["OUTPUT_ENDPOINT_TOKEN"]
    with open(path, "rb") as f:
        r = requests.post(endpoint, headers=headers, files={"video": (Path(path).name, f, "video/mp4")}, data={"question_id": qid}, timeout=180)
    r.raise_for_status()
    data = r.json() if r.content else {}
    return data.get("url") or data.get("video_url") or data.get("location")


def update_doc(service, block: dict, result: dict, url: str | None):
    doc = get_doc(service); runs = flatten(doc.get("body", {}).get("content", [])); full = text_of(runs)
    qid = block["question_id"]
    start = full.find(qid)
    if start < 0: return
    next_q = re.search(r"(?:Question_ID|Question ID)\s*:", full[start + len(qid):], re.I)
    end = start + len(qid) + (next_q.start() if next_q else len(full))
    chunk = full[start:end]
    replacement = (f"\n[MANUS #674EA7] Link tệp Video 9:16: {url or 'artifact của GitHub Actions'}"
                   f" | Dung lượng: {result['size_mb']:.2f} MB | Thời lượng thực tế: {result['duration_seconds']:.2f} giây\n"
                   "Trạng thái: [5_MANUS_RENDERED]\n")
    insert_at = start + len(chunk)
    requests = [{"insertText": {"location": {"index": insert_at}, "text": replacement}}]
    # Replace the status by absolute document indexes, not replaceAllText, so other blocks stay untouched.
    old_status = re.search(r"\[[0-9]+_[A-Z_]+\]", chunk)
    if old_status:
        status_start = start + old_status.start()
        requests.append({"deleteContentRange": {"range": {"startIndex": status_start, "endIndex": status_start + len(old_status.group(0))}}})
        requests.append({"insertText": {"location": {"index": status_start}, "text": "[5_MANUS_RENDERED]"}})
    requests.append({"updateTextStyle": {"range": {"startIndex": insert_at, "endIndex": insert_at + len(replacement)}, "textStyle": PURPLE, "fields": "foregroundColor"}})
    service.documents().batchUpdate(documentId=DOC_ID, body={"requests": requests}).execute()


def main():
    service = build("docs", "v1", credentials=credentials(), cache_discovery=False)
    doc = get_doc(service)
    blocks = parse_blocks(text_of(flatten(doc.get("body", {}).get("content", []))))
    approved = [b for b in blocks if b.get("status") == "[4_ULTRA_APPROVED]"][:3]
    if not approved:
        print("Không có block [4_ULTRA_APPROVED].")
        return 0
    input_path = Path("/tmp/approved_blocks.json"); input_path.write_text(json.dumps(approved, ensure_ascii=False), encoding="utf-8")
    from .render_engine import render_block
    out = Path("out"); out.mkdir(exist_ok=True)
    for block in approved:
        result = render_block(block, out, os.getenv("TTS_VOICE", "vi-VN-HoaiMyNeural"), os.getenv("TTS_RATE", "+7%"))
        url = upload(result["path"], block["question_id"])
        update_doc(service, block, result, url)
        print(json.dumps({**result, "url": url}, ensure_ascii=False))
    return 0

if __name__ == "__main__": sys.exit(main())
