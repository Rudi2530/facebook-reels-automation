#!/usr/bin/env python3
"""
Facebook Reels batch publisher.
- Finds licensed stock footage through Pixabay's official API.
- Creates 5 vertical clips with original Indonesian motivational text overlays.
- Publishes through Meta's official Page Reels API when PUBLISH=true.

This is an automation/template engine, not a generative-AI model. It does not
scrape YouTube or download arbitrary social-media videos.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import time
import textwrap
from pathlib import Path
from typing import Any

import requests

PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
FB_PAGE_ID = os.getenv("FB_PAGE_ID", "").strip()
FB_PAGE_ACCESS_TOKEN = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()
FB_GRAPH_VERSION = os.getenv("FB_GRAPH_VERSION", "").strip()  # set to a supported version, e.g. v27.0
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()  # optional second source
PUBLISH = os.getenv("PUBLISH", "false").lower() == "true"
CLIPS_PER_RUN = int(os.getenv("CLIPS_PER_RUN", "5"))
CLIP_SECONDS = int(os.getenv("CLIP_SECONDS", "25"))
OUTPUT_DIR = Path("output")
WORK_DIR = Path("work")

QUERIES = [
    "sunrise mountain", "person walking nature", "ocean waves",
    "forest sunlight", "mountain landscape", "sunset sky",
    "road journey", "waterfall nature", "clouds time lapse",
    "green nature"
]

QUOTES = [
    "Jangan menyerah. Langkah kecil hari ini bisa menjadi awal perubahan besar.",
    "Tidak perlu berlari lebih cepat dari orang lain. Teruslah bergerak maju.",
    "Kesulitan bukan akhir perjalanan, tetapi kesempatan untuk menjadi lebih kuat.",
    "Fokus pada proses. Hasil baik membutuhkan waktu dan kesabaran.",
    "Hari yang berat bukan berarti hidupmu gagal. Besok selalu membawa peluang baru.",
    "Berani memulai adalah kemenangan pertama. Berani bertahan adalah kemenangan berikutnya.",
    "Jangan bandingkan perjalananmu dengan orang lain. Setiap orang punya waktunya.",
    "Tetap rendah hati saat berhasil dan tetap kuat saat menghadapi ujian.",
    "Masa depan dibangun dari keputusan kecil yang kamu ambil hari ini.",
    "Istirahatlah jika lelah, tetapi jangan menyerah pada impianmu."
]

HASHTAGS = "#MotivasiHidup #Inspirasi #Semangat #KataBijak #ReelsIndonesia"


def require_env() -> None:
    if not PIXABAY_API_KEY:
        raise RuntimeError("Secret PIXABAY_API_KEY belum diisi.")
    if PUBLISH:
        missing = [name for name, value in {
            "FB_PAGE_ID": FB_PAGE_ID,
            "FB_PAGE_ACCESS_TOKEN": FB_PAGE_ACCESS_TOKEN,
            "FB_GRAPH_VERSION": FB_GRAPH_VERSION,
        }.items() if not value]
        if missing:
            raise RuntimeError("Secret belum diisi: " + ", ".join(missing))
    if CLIPS_PER_RUN < 1 or CLIPS_PER_RUN > 10:
        raise RuntimeError("CLIPS_PER_RUN harus antara 1 dan 10.")


def check_ffmpeg() -> None:
    for command in ("ffmpeg", "ffprobe"):
        try:
            subprocess.run([command, "-version"], check=True, capture_output=True)
        except Exception as exc:
            raise RuntimeError(f"{command} tidak tersedia di runner.") from exc


def search_pixabay() -> list[dict[str, Any]]:
    """Collect candidates from Pixabay's official video API."""
    session = requests.Session()
    candidates: list[dict[str, Any]] = []
    seen: set[int] = set()

    for query in random.sample(QUERIES, k=len(QUERIES)):
        response = session.get(
            "https://pixabay.com/api/videos/",
            params={
                "key": PIXABAY_API_KEY,
                "q": query,
                "per_page": 50,
                "safesearch": "true",
                "order": "popular",
            },
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        for item in payload.get("hits", []):
            video_id = item.get("id")
            duration = int(item.get("duration", 0))
            videos = item.get("videos", {})
            # Prefer large; medium is a fallback if large is unavailable.
            file_info = videos.get("large") or videos.get("medium")
            if not video_id or video_id in seen or duration < CLIP_SECONDS:
                continue
            if not file_info or not file_info.get("url"):
                continue
            seen.add(video_id)
            candidates.append({
                "id": video_id,
                "duration": duration,
                "url": file_info["url"],
                "page_url": item.get("pageURL", ""),
                "tags": item.get("tags", ""),
                "source": "Pixabay",
            })
        if len(candidates) >= CLIPS_PER_RUN * 3:
            break

    # Optional second stock source. If no Pexels key is available, Pixabay remains active.
    if PEXELS_API_KEY:
        for query in random.sample(QUERIES, k=min(4, len(QUERIES))):
            response = session.get(
                "https://api.pexels.com/videos/search",
                headers={"Authorization": PEXELS_API_KEY},
                params={"query": query, "per_page": 20, "orientation": "portrait"},
                timeout=30,
            )
            response.raise_for_status()
            for item in response.json().get("videos", []):
                video_id = item.get("id")
                duration = int(item.get("duration", 0))
                files = sorted(
                    item.get("video_files", []),
                    key=lambda f: (f.get("width", 0) * f.get("height", 0)),
                    reverse=True,
                )
                usable = next((f for f in files if f.get("link")), None)
                if not video_id or duration < CLIP_SECONDS or not usable:
                    continue
                candidates.append({
                    "id": f"pexels-{video_id}",
                    "duration": duration,
                    "url": usable["link"],
                    "page_url": item.get("url", ""),
                    "tags": "Pexels stock video",
                    "source": "Pexels",
                })
        # Randomize across sources and avoid duplicate source IDs.
        deduped = {}
        for item in candidates:
            deduped[item["id"]] = item
        candidates = list(deduped.values())

    random.shuffle(candidates)
    if len(candidates) < CLIPS_PER_RUN:
        raise RuntimeError(
            f"Hanya menemukan {len(candidates)} video yang cukup panjang; "
            f"butuh {CLIPS_PER_RUN}. Coba jalankan ulang nanti."
        )
    return candidates


def download_video(url: str, destination: Path) -> None:
    with requests.get(url, stream=True, timeout=(30, 180)) as response:
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
    if not destination.exists() or destination.stat().st_size < 100_000:
        raise RuntimeError("Unduhan video gagal atau file terlalu kecil.")


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path)
        ],
        check=True, capture_output=True, text=True
    )
    return float(result.stdout.strip())


def safe_drawtext(text: str, path: Path) -> str:
    """Write text to file; FFmpeg textfile avoids shell escaping problems."""
    wrapped = "\\n".join(textwrap.wrap(text, width=25))
    path.write_text(wrapped, encoding="utf-8")
    return str(path.resolve()).replace("\\", "/")


def render_reel(source: Path, destination: Path, quote: str, index: int) -> None:
    duration = probe_duration(source)
    clip_len = min(CLIP_SECONDS, int(duration))
    if clip_len < 10:
        raise RuntimeError(f"Video terlalu pendek: {source.name}")

    max_start = max(0, int(duration) - clip_len)
    start = random.randint(0, max_start) if max_start else 0
    text_path = WORK_DIR / f"quote_{index}.txt"
    text_file = safe_drawtext(quote, text_path)

    # Crop-to-fill 9:16; muted to avoid carrying potentially unlicensed music/audio.
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        "drawbox=x=50:y=650:w=980:h=620:color=black@0.42:t=fill,"
        f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
        f"textfile='{text_file}':fontcolor=white:fontsize=58:"
        "line_spacing=18:fix_bounds=true:"
        "x=(w-text_w)/2:y=(h-text_h)/2"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", str(start), "-i", str(source),
            "-t", str(clip_len), "-vf", vf,
            "-an", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(destination)
        ],
        check=True
    )


def publish_reel(video_path: Path, caption: str) -> str:
    """Upload one MP4 using Meta's Page Reels resumable-upload flow."""
    base = f"https://graph.facebook.com/{FB_GRAPH_VERSION}/{FB_PAGE_ID}/video_reels"

    start_response = requests.post(
        base,
        data={
            "upload_phase": "start",
            "access_token": FB_PAGE_ACCESS_TOKEN,
        },
        timeout=60,
    )
    start_response.raise_for_status()
    start_data = start_response.json()
    video_id = start_data.get("video_id")
    upload_url = start_data.get("upload_url")
    if not video_id or not upload_url:
        raise RuntimeError(f"Meta tidak mengembalikan video_id/upload_url: {start_data}")

    size = video_path.stat().st_size
    with video_path.open("rb") as video_file:
        upload_response = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {FB_PAGE_ACCESS_TOKEN}",
                "offset": "0",
                "file_size": str(size),
                "Content-Type": "application/octet-stream",
            },
            data=video_file,
            timeout=(60, 900),
        )
    upload_response.raise_for_status()

    finish_response = requests.post(
        base,
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": caption,
            "access_token": FB_PAGE_ACCESS_TOKEN,
        },
        timeout=120,
    )
    finish_response.raise_for_status()
    finish_data = finish_response.json()
    if finish_data.get("success") is False:
        raise RuntimeError(f"Meta gagal menerbitkan Reel: {finish_data}")
    return str(video_id)


def main() -> int:
    require_env()
    check_ffmpeg()
    OUTPUT_DIR.mkdir(exist_ok=True)
    WORK_DIR.mkdir(exist_ok=True)

    candidates = search_pixabay()
    selected = candidates[:CLIPS_PER_RUN]
    quote_pool = random.sample(QUOTES, k=CLIPS_PER_RUN)
    published = 0

    print(f"Menyiapkan {CLIPS_PER_RUN} Reels. Mode publish: {PUBLISH}")
    for index, (item, quote) in enumerate(zip(selected, quote_pool), start=1):
        raw = WORK_DIR / f"source_{index}.mp4"
        reel = OUTPUT_DIR / f"reel_{index}.mp4"
        print(f"[{index}/{CLIPS_PER_RUN}] Unduh video {item.get('source', 'stock')} ID {item['id']}")
        download_video(item["url"], raw)
        render_reel(raw, reel, quote, index)

        caption = f"{quote}\n\n{HASHTAGS}\n\nFootage: {item.get('source', 'stock video')} (ID {item['id']})."
        if PUBLISH:
            video_id = publish_reel(reel, caption)
            published += 1
            print(f"Berhasil mengirim Reel {index}; Meta video_id={video_id}")
            # Space uploads out a little; avoids firing all requests at once.
            if index < CLIPS_PER_RUN:
                time.sleep(90)
        else:
            print(f"DRY RUN: hasil dibuat di {reel}; belum diunggah.")
            print(f"Caption: {caption}")

    print(f"Selesai. Reels berhasil dipublikasikan: {published}/{CLIPS_PER_RUN}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise
