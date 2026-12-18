"""Render approved question blocks into mobile-first 9:16 MP4 files."""
from __future__ import annotations
import argparse, asyncio, html, json, re, subprocess, tempfile
from pathlib import Path
from typing import Any

from pydub import AudioSegment
import edge_tts
from playwright.sync_api import sync_playwright

W, H = 1080, 1920
PURPLE = "#674EA7"
PAUSE_RE = re.compile(r"\[nghỉ\s+([0-9]+(?:\.[0-9]+)?)s\]", re.I)


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value)[:80]


def split_pause(text: str):
    parts = []
    pos = 0
    for m in PAUSE_RE.finditer(text):
        if m.start() > pos:
            parts.append(("text", text[pos:m.start()].strip()))
        parts.append(("pause", float(m.group(1))))
        pos = m.end()
    if text[pos:].strip():
        parts.append(("text", text[pos:].strip()))
    return parts


async def synthesize_tts(text: str, output: Path, voice: str = "vi-VN-HoaiMyNeural", rate: str = "+7%"):
    audio = AudioSegment.empty()
    with tempfile.TemporaryDirectory() as td:
        for i, (kind, value) in enumerate(split_pause(text)):
            if kind == "pause":
                audio += AudioSegment.silent(duration=int(value * 1000), frame_rate=24000)
                continue
            if not value:
                continue
            path = Path(td) / f"part_{i}.mp3"
            await edge_tts.Communicate(value, voice=voice, rate=rate).save(str(path))
            audio += AudioSegment.from_file(path)
    if len(audio) == 0:
        audio = AudioSegment.silent(duration=500)
    audio.export(output, format="mp3", bitrate="128k")
    return len(audio) / 1000.0


def scene_html(block: dict[str, Any], beat: dict[str, Any], index: int) -> str:
    visual = html.escape(str(beat.get("visual", "")).replace("\\n", "\n")).replace("\n", "<br>")
    formula = html.escape(str(beat.get("formula", "")))
    bm = html.escape(str(block.get("bm_code", "BM_xxx")))
    title = html.escape(str(block.get("title", block.get("question_id", "Câu hỏi"))))
    formula_box = f'<div class="formula">{formula}</div>' if formula else ""
    return f'''<!doctype html><html><head><meta charset="utf-8"><style>
    *{{box-sizing:border-box}} html,body{{margin:0;width:{W}px;height:{H}px;background:#10131c;color:#f7f7fb;font-family:Arial,"Noto Sans",sans-serif}}
    body{{padding:180px 80px 220px;position:relative;overflow:hidden;background:linear-gradient(145deg,#10131c 0%,#1d2130 55%,#31224a 100%)}}
    .brand{{position:absolute;top:94px;left:80px;color:#c8b4f3;font-size:26px;font-weight:700;letter-spacing:1px}}
    .step{{position:absolute;top:102px;right:80px;color:#b8a1e8;font-size:24px}}
    .content{{height:100%;display:flex;flex-direction:column;justify-content:center;gap:38px}}
    .eyebrow{{color:#c8b4f3;font-size:30px;font-weight:700;text-transform:uppercase;letter-spacing:2px}}
    h1{{font-size:48px;line-height:1.16;margin:0;color:#fff}}
    .visual{{font-size:58px;line-height:1.22;font-weight:700;white-space:normal}}
    .formula{{font-size:66px;line-height:1.2;color:#f4d879;background:#29213c;border:3px solid #674EA7;border-radius:24px;padding:28px 32px;text-align:center}}
    .highlight{{height:12px;width:210px;background:#f4d879;border-radius:8px}}
    .bm{{position:absolute;bottom:90px;left:80px;right:80px;border:2px solid #674EA7;color:#e6dcfb;border-radius:18px;padding:18px 22px;font-size:28px;font-weight:700}}
    .foot{{position:absolute;bottom:38px;left:80px;color:#a8a9b5;font-size:20px}}
    </style></head><body><div class="brand">HỌC GÌ HỌC ĐI · hocgihocdi.online</div><div class="step">NHỊP {index+1}/3</div>
    <main class="content"><div class="eyebrow">{title}</div><h1>{visual}</h1>{formula_box}<div class="highlight"></div></main>
    <div class="bm">Xem nhanh: {bm}</div><div class="foot">MANUS · #674EA7 · [4_ULTRA_APPROVED]</div></body></html>'''


def render_block(block: dict[str, Any], output_dir: Path, voice: str, rate: str) -> dict[str, Any]:
    qid = str(block["question_id"])
    work = output_dir / f".work_{_safe_name(qid)}"
    work.mkdir(parents=True, exist_ok=True)
    beats = block.get("beats", [])
    if len(beats) != 3:
        raise ValueError(f"{qid}: beats phải có đúng 3 nhịp")
    durations = []
    audios = []
    # edge-tts is async; complete all synthesis before entering Playwright's sync runtime.
    for i, beat in enumerate(beats):
        audio = work / f"beat_{i}.mp3"
        duration = asyncio.run(synthesize_tts(str(beat.get("tts", "")), audio, voice, rate))
        durations.append(max(duration, 1.0))
        audios.append(audio)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        for i, beat in enumerate(beats):
            page.set_content(scene_html(block, beat, i), wait_until="load")
            page.screenshot(path=str(work / f"beat_{i}.png"), full_page=True)
        browser.close()
    concat = work / "concat.txt"
    concat.write_text("\n".join(f"file '{p.resolve()}'\nduration {d:.3f}" for p, d in zip(sorted(work.glob("beat_*.png")), durations)) + "\n", encoding="utf-8")
    all_audio = AudioSegment.empty()
    for p in audios:
        all_audio += AudioSegment.from_file(p)
    audio_path = work / "voice.mp3"
    all_audio.export(audio_path, format="mp3", bitrate="128k")
    out = output_dir / f"{_safe_name(qid)}.mp4"
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(audio_path), "-r", "30", "-vf", "scale=1080:1920:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "27", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    seconds = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(out)], text=True).strip())
    size_bytes = out.stat().st_size
    if size_bytes >= 7 * 1024 * 1024:
        raise RuntimeError(f"{qid}: output {size_bytes / 1024 / 1024:.2f}MB vượt giới hạn 7MB")
    return {"question_id": qid, "path": str(out), "duration_seconds": round(seconds, 2), "size_bytes": size_bytes, "size_mb": round(size_bytes / 1024 / 1024, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_json", type=Path)
    ap.add_argument("--output-dir", type=Path, default=Path("out"))
    ap.add_argument("--voice", default="vi-VN-HoaiMyNeural")
    ap.add_argument("--rate", default="+7%")
    args = ap.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    blocks = json.loads(args.input_json.read_text(encoding="utf-8"))
    results = [render_block(b, args.output_dir, args.voice, args.rate) for b in blocks if b.get("status") == "[4_ULTRA_APPROVED]"]
    (args.output_dir / "render_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
