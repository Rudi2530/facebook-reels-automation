
#!/usr/bin/env python3
"""Create Islamic motivational Reels and optionally publish to Facebook."""

from __future__ import annotations

import os
import random
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

import requests

# ==============================
# CONFIGURATION
# ==============================

PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()

FB_PAGE_ID = os.getenv("FB_PAGE_ID", "").strip()
FB_PAGE_ACCESS_TOKEN = os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip()

FB_GRAPH_VERSION = os.getenv("FB_GRAPH_VERSION", "v27.0").strip()

# Tetap false selama pengujian
PUBLISH = os.getenv("PUBLISH", "false").lower() == "true"

CLIP_SECONDS = int(os.getenv("CLIP_SECONDS", "25"))

OUTPUT_DIR = Path("output")
WORK_DIR = Path("work")


# ==============================
# ISLAMIC VIDEO SEARCH
# ==============================

QUERIES = [
    "Kaaba Mecca pilgrims",
    "Masjid al Haram Mecca",
    "Muslim pilgrims tawaf",
    "beautiful mosque sunset",
    "mosque golden hour",
    "Islamic mosque architecture",
    "mosque night lights",
    "Muslim reading Quran",
    "Muslim praying mosque",
    "peaceful mosque sunrise",
    "Muslim prayer hands",
    "Islamic architecture nature",
    "Medina green dome mosque",
    "beautiful Islamic interior",
    "mosque courtyard",
]


# ==============================
# ISLAMIC QUOTES
# ==============================

QUOTES = [
    "Jangan pernah lelah berdoa, sebab Allah selalu mendengar setiap doa hamba-Nya.",
    "Saat dunia terasa berat, ingatlah bahwa pertolongan Allah selalu dekat.",
    "Perbaiki shalatmu, maka Allah akan memperbaiki hidupmu.",
    "Tidak ada air mata yang sia-sia ketika jatuh dalam doa kepada Allah.",
    "Bersabarlah, sebab Allah mengetahui waktu terbaik untuk setiap jawaban.",
    "Jangan iri dengan rezeki orang lain, karena Allah telah mengatur bagianmu.",
    "Hati akan tenang ketika selalu mengingat Allah.",
    "Seindah apa pun dunia, akhirat tetap menjadi tujuan utama.",
    "Jangan menyerah dalam hijrah, meskipun langkahmu masih tertatih.",
    "Semoga setiap langkah kita selalu berada dalam ridha Allah.",
    "Ketika tidak ada manusia yang memahami, Allah selalu mengetahui isi hatimu.",
    "Perbanyak syukur, karena nikmat Allah jauh lebih banyak daripada keluhan kita.",
]

HASHTAGS = (
    "#RenunganIslami #MotivasiIslami "
    "#Sabar #Syukur #Tawakal #ReelsIndonesia"
)


# ==============================
# CHECK CONFIGURATION
# ==============================

def check_config() -> None:
    if not PIXABAY_API_KEY:
        raise RuntimeError("Secret PIXABAY_API_KEY belum diisi.")

    if PUBLISH:
        missing = [
            name for name, value in {
                "FB_PAGE_ID": FB_PAGE_ID,
                "FB_PAGE_ACCESS_TOKEN": FB_PAGE_ACCESS_TOKEN,
            }.items() if not value
        ]

        if missing:
            raise RuntimeError(
                "Secret Meta belum diisi: " + ", ".join(missing)
            )

    if not (10 <= CLIP_SECONDS <= 60):
        raise RuntimeError("CLIP_SECONDS harus 10 sampai 60.")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True
    )


def check_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        try:
            run([tool, "-version"])
        except Exception as exc:
            raise RuntimeError(
                f"{tool} tidak tersedia."
            ) from exc


# ==============================
# PIXABAY VIDEO
# ==============================

def pixabay_candidates(
    session: requests.Session
) -> list[dict[str, Any]]:

    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for query in random.sample(QUERIES, len(QUERIES)):
        response = session.get(
            "https://pixabay.com/api/videos/",
            params={
                "key": PIXABAY_API_KEY,
                "q": query,
                "per_page": 30,
                "safesearch": "true",
                "order": "popular",
                "lang": "en",
            },
            timeout=30,
        )

        response.raise_for_status()

        for item in response.json().get("hits", []):
            video_id = str(item.get("id", ""))
            duration = int(item.get("duration", 0))

            renditions = item.get("videos", {})

            rendition = (
                renditions.get("medium")
                or renditions.get("small")
            )

            if (
                video_id
                and video_id not in seen
                and duration >= CLIP_SECONDS
                and rendition
                and rendition.get("url")
            ):
                seen.add(video_id)

                results.append({
                    "id": video_id,
                    "duration": duration,
                    "url": rendition["url"],
                    "page_url": item.get("pageURL", ""),
                    "creator": item.get("user", "Pixabay"),
                    "source": "Pixabay",
                })

        if len(results) >= 15:
            break

    return results


# ==============================
# PEXELS VIDEO
# ==============================

def pexels_candidates(
    session: requests.Session
) -> list[dict[str, Any]]:

    if not PEXELS_API_KEY:
        return []

    results: list[dict[str, Any]] = []

    queries = random.sample(
        QUERIES,
        min(4, len(QUERIES))
    )

    for query in queries:
        response = session.get(
            "https://api.pexels.com/videos/search",
            headers={
                "Authorization": PEXELS_API_KEY
            },
            params={
                "query": query,
                "per_page": 20,
                "orientation": "portrait",
            },
            timeout=30,
        )

        response.raise_for_status()

        for item in response.json().get("videos", []):
            duration = int(item.get("duration", 0))

            files = sorted(
                item.get("video_files", []),
                key=lambda f: (
                    f.get("width", 0) * f.get("height", 0)
                ),
                reverse=True,
            )

            chosen = next(
                (f for f in files if f.get("link")),
                None
            )

            if duration >= CLIP_SECONDS and chosen:
                user = item.get("user", {}) or {}

                results.append({
                    "id": f"pexels-{item.get('id')}",
                    "duration": duration,
                    "url": chosen["link"],
                    "page_url": item.get("url", ""),
                    "creator": user.get("name", "Pexels"),
                    "source": "Pexels",
                })

    return results


# ==============================
# SELECT VIDEO
# ==============================

def get_candidate() -> dict[str, Any]:

    session = requests.Session()

    candidates = (
        pixabay_candidates(session)
        + pexels_candidates(session)
    )

    if not candidates:
        raise RuntimeError(
            "Tidak menemukan video yang sesuai dari sumber API."
        )

    return random.choice(candidates)


# ==============================
# DOWNLOAD VIDEO
# ==============================

def download_video(url: str, destination: Path) -> None:

    with requests.get(
        url,
        stream=True,
        timeout=(30, 180)
    ) as response:

        response.raise_for_status()

        with destination.open("wb") as output:
            for chunk in response.iter_content(1024 * 1024):
                if chunk:
                    output.write(chunk)

    if (
        not destination.exists()
        or destination.stat().st_size < 100_000
    ):
        raise RuntimeError(
            "File video terlalu kecil atau unduhan gagal."
        )


# ==============================
# VIDEO DURATION
# ==============================

def duration_of(path: Path) -> float:

    result = run([
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ])

    return float(result.stdout.strip())


# ==============================
# CREATE ISLAMIC REEL
# ==============================

def render_reel(
    source: Path,
    output: Path,
    quote: str
) -> None:

    duration = duration_of(source)

    clip_len = min(
        CLIP_SECONDS,
        int(duration)
    )

    if clip_len < 10:
        raise RuntimeError(
            "Durasi sumber terlalu pendek."
        )

    start = random.randint(
        0,
        max(0, int(duration) - clip_len)
    )

    text_file = WORK_DIR / "overlay.txt"

    wrapped = "\n".join(
        textwrap.wrap(
            quote,
            width=25,
            break_long_words=False
        )
    )

    text_file.write_text(
        wrapped,
        encoding="utf-8"
    )

    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"

        # Latar tulisan hijau gelap
        "drawbox=x=65:y=500:w=950:h=920:"
        "color=0x07131D@0.72:t=fill,"

        # Judul emas
        "drawtext="
        "fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
        "text='RENUNGAN ISLAMI':"
        "fontcolor=0xF5D27A:"
        "fontsize=48:"
        "x=(w-text_w)/2:"
        "y=650:"
        "alpha='min(1\\,max(0\\,(t-0.5)/1.2))',"

        # Renungan putih, setiap baris rata tengah
        "drawtext="
        "fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:"
        f"textfile='{text_file.resolve()}':"
        "expansion=none:"
        "text_align=center:"
        "fontcolor=white:"
        "fontsize=49:"
        "line_spacing=24:"
        "fix_bounds=true:"
        "shadowcolor=black@0.6:"
        "shadowx=2:"
        "shadowy=2:"
        "x=(w-text_w)/2:"
        "y=(h-text_h)/2+40:"
        "alpha='min(1\\,max(0\\,(t-2)/1.5))'"
    )

    try:
        run([
            "ffmpeg",
            "-y",
            "-ss", str(start),
            "-i", str(source),
            "-t", str(clip_len),
            "-vf", vf,
            "-an",
            "-r", "30",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "23",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(output),
        ])

    except subprocess.CalledProcessError as exc:
        error = exc.stderr or str(exc)

        raise RuntimeError(
            "Gagal membuat video dengan FFmpeg:\n" + error[-4000:]
        ) from exc


# ==============================
# PUBLISH FACEBOOK REEL
# ==============================

def publish_reel(
    video_path: Path,
    caption: str
) -> dict[str, Any]:

    endpoint = (
        f"https://graph.facebook.com/"
        f"{FB_GRAPH_VERSION}/{FB_PAGE_ID}/video_reels"
    )

    start_response = requests.post(
        endpoint,
        data={
            "upload_phase": "start",
            "access_token": FB_PAGE_ACCESS_TOKEN,
        },
        timeout=60,
    )

    start_response.raise_for_status()

    data = start_response.json()

    video_id = data.get("video_id")
    upload_url = data.get("upload_url")

    if not video_id or not upload_url:
        raise RuntimeError(
            f"Meta tidak mengembalikan video_id/upload_url: {data}"
        )

    size = video_path.stat().st_size

    with video_path.open("rb") as file_handle:

        transfer = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {FB_PAGE_ACCESS_TOKEN}",
                "offset": "0",
                "file_size": str(size),
                "Content-Type": "application/octet-stream",
            },
            data=file_handle,
            timeout=(60, 900),
        )

    transfer.raise_for_status()

    finish = requests.post(
        endpoint,
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": caption,
            "access_token": FB_PAGE_ACCESS_TOKEN,
        },
        timeout=120,
    )

    finish.raise_for_status()

    result = finish.json()

    if result.get("success") is False:
        raise RuntimeError(
            f"Meta gagal menerbitkan Reel: {result}"
        )

    return {
        "video_id": str(video_id),
        **result
    }


# ==============================
# MAIN PROGRAM
# ==============================

def main() -> None:

    check_config()
    check_ffmpeg()

    OUTPUT_DIR.mkdir(exist_ok=True)
    WORK_DIR.mkdir(exist_ok=True)

    candidate = get_candidate()

    quote = random.choice(QUOTES)

    stamp = time.strftime(
        "%Y%m%d-%H%M%S",
        time.gmtime()
    )

    source = WORK_DIR / f"source-{stamp}.mp4"

    output = OUTPUT_DIR / f"reel-{stamp}.mp4"

    print(
        f"Sumber: {candidate['source']} | "
        f"ID: {candidate['id']}"
    )

    download_video(
        candidate["url"],
        source
    )

    render_reel(
        source,
        output,
        quote
    )

    attribution = (
        f"Video: {candidate['source']} — "
        f"{candidate['page_url']}"
    )

    caption = (
        f"{quote}\n\n"
        f"{HASHTAGS}\n\n"
        f"{attribution}"
    )

    print(f"Video siap: {output}")

    print(f"Caption:\n{caption}")

    if PUBLISH:

        published = publish_reel(
            output,
            caption
        )

        print(
            f"Reel dikirim ke Meta. Respons: {published}"
        )

    else:

        print(
            "DRY RUN: belum diunggah. "
            "Periksa artifact output terlebih dahulu."
        )


if __name__ == "__main__":

    try:
        main()

    except Exception as exc:

        print(
            f"ERROR: {exc}",
            file=sys.stderr
        )

        raise
