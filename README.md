# hocgihocdi-video-worker

Xưởng render video dọc 9:16 chạy một lần trên GitHub Actions, không cần Manus giữ vòng lặp chờ. Worker lấy tối đa **3 block** đã có trạng thái `[4_ULTRA_APPROVED]` mỗi lần chạy, tạo TTS tiếng Việt bằng `edge-tts`, dựng 3 cảnh HTML/CSS + Playwright, ghép H.264/AAC bằng FFmpeg và cập nhật metadata về Google Docs.

## Chạy nhanh trong 2 phút

1. Tạo GitHub repository `hocgihocdi-video-worker` và bật GitHub Actions.
2. Vào **Settings → Secrets and variables → Actions**, thêm:
   - `GOOGLE_SERVICE_ACCOUNT_JSON`: toàn bộ JSON service account (hoặc dùng `GOOGLE_SERVICE_ACCOUNT_JSON_B64`). Chia sẻ Google Doc cho email service account với quyền Editor.
   - `GOOGLE_DOC_ID`: `1qY8Zo6xGrCIMHIKKYeoJpGNDVuexjPYt_wEJM48EsEk`.
   - `OUTPUT_ENDPOINT_URL` (tuỳ chọn): endpoint nhận multipart `video` và trường `question_id`; nếu bỏ trống, workflow lưu MP4 thành artifact.
   - `OUTPUT_ENDPOINT_TOKEN` (tuỳ chọn): Bearer token cho endpoint.
3. Vào **Actions → Render approved videos → Run workflow** để chạy thử. Cron `*/30 * * * *` chạy mỗi 30 phút.

Google Cloud API cần bật **Google Docs API**. Với endpoint MUSE, server nên trả JSON có `url` (hoặc `video_url`). Nếu endpoint không có, link artifact sẽ được ghi khi có thể.

## Input JSON

Có thể chạy cục bộ với `python -m src.render_engine examples/sample_blocks.json --output-dir out`. Mỗi block gồm `question_id`, `bm_code`, `status`, và `beats` gồm đúng 3 nhịp; mỗi nhịp có `visual`, `tts`, có thể thêm `formula` và `duration_hint`.

## Cục bộ

```bash
sudo apt-get install -y ffmpeg
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
playwright install --with-deps chromium
python -m src.render_engine examples/sample_blocks.json --output-dir out
```

Màu ghi của MANUS là `#674EA7`. Safe zone: trên 180px, dưới 220px, hai bên 80px. Output: 1080×1920, 30fps, H.264 `yuv420p`, AAC 128kbps, `+faststart`, tối đa 7MB.

## Pilot hiện tại

Thư mục `pilot_samples/` chứa 3 MP4 được render lại từ các Block `8861`, `14`, `4` sau khi ULTRA duyệt `[4_ULTRA_APPROVED]` lúc `2026-12-19 00:30`, dùng đúng cột kịch bản và lời thoại TTS mới nhất được re-fetch từ Google Doc.
