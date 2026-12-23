
#!/usr/bin/env python3
"""Create Islamic motivational Facebook Reels."""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import textwrap
import time
import unicodedata
from pathlib import Path
from typing import Any

import requests


# ==================================
# PENGATURAN
# ==================================

PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
FB_PAGE_ID = os.getenv("FB_PAGE_ID", "").strip()
FB_PAGE_ACCESS_TOKEN = os.getenv(
    "FB_PAGE_ACCESS_TOKEN", ""
).strip()

FB_GRAPH_VERSION = os.getenv("FB_GRAPH_VERSION", "v27.0").strip()

# Tetap false untuk pengujian
PUBLISH = os.getenv("PUBLISH", "false").lower() == "true"
CLIP_SECONDS = int(os.getenv("CLIP_SECONDS", "25"))

OUTPUT_DIR = Path("output")
WORK_DIR = Path("work")


# ==================================
# VIDEO ISLAMI
# ==================================

QUERIES = [
    "Kaaba Mecca",
    "Masjid al Haram",
    "Muslim prayer mosque",
    "Quran reading",
    "Islamic mosque",
    "Medina mosque",
    "Muslim praying",
    "mosque sunset",
    "mosque architecture",
    "Muslim pilgrimage",
    "mosque interior",
    "Islamic worship",
]

ISLAMIC_TERMS = [
    "kaaba", "kabah", "mecca", "makkah",
    "masjid", "mosque", "muslim", "islam",
    "quran", "koran", "prayer", "praying",
    "medina", "nabawi", "pilgrim",
    "pilgrimage", "tawaf", "ramadan", "worship",
]


# ==================================
# KATA-KATA RENUNGAN
# ==================================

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


# ==================================
# PEMERIKSAAN
# ==================================

def check_config() -> None:
    if not PIXABAY_API_KEY:
        raise RuntimeError("Secret PIXABAY_API_KEY belum diisi.")

    if PUBLISH:
        missing = [
            name
            for name, value in {
                "FB_PAGE_ID": FB_PAGE_ID,
                "FB_PAGE_ACCESS_TOKEN": FB_PAGE_ACCESS_TOKEN,
            }.items()
            if not value
        ]

        if missing:
            raise RuntimeError(
                "Secret Meta belum diisi: " + ", ".join(missing)
            )

    if not 10 <= CLIP_SECONDS <= 60:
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


# ==================================
# FILTER VIDEO ISLAMI
# ==================================

def is_islamic_video(item: dict[str, Any]) -> bool:
    tags = str(item.get("tags", "")).lower()
    description = tags + " " + str(
        item.get("pageURL", "")
    ).lower()

    return any(
        term in description
        for term in ISLAMIC_TERMS
    )


# ==================================
# MENCARI VIDEO PIXABAY
# ==================================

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
            videos = item.get("videos", {})

            rendition = (
                videos.get("medium")
                or videos.get("small")
            )

            if not (
                video_id
                and video_id not in seen
                and duration >= CLIP_SECONDS
                and rendition
                and rendition.get("url")
            ):
                continue

            if not is_islamic_video(item):
                continue

            seen.add(video_id)

            results.append({
                "id": video_id,
                "duration": duration,
                "url": rendition["url"],
                "page_url": item.get("pageURL", ""),
                "creator": item.get("user", "Pixabay"),
                "source": "Pixabay",
            })

        if len(results) >= 10:
            break

    return results


def get_candidate() -> dict[str, Any]:
    session = requests.Session()
    candidates = pixabay_candidates(session)

    if not candidates:
        raise RuntimeError(
            "Tidak menemukan video Islami yang sesuai. "
            "Silakan jalankan kembali nanti."
        )

    return random.choice(candidates)


# ==================================
# DOWNLOAD VIDEO
# ==================================

def download_video(
    url: str,
    destination: Path
) -> None:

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


# ==================================
# MEMBACA DURASI VIDEO
# ==================================

def duration_of(path: Path) -> float:
    result = run([
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ])

    return float(result.stdout.strip())


# ==================================
# MEMBERSIHKAN TULISAN
# ==================================

def clean_quote(quote: str) -> str:
    quote = unicodedata.normalize("NFC", quote)

    quote = "".join(
        char
        for char in quote
        if unicodedata.category(char)[0] != "C"
    )

    return re.sub(r"\s+", " ", quote).strip()


# ==================================
# MEMBUAT TAMPILAN REELS
# ==================================

def render_reel(
    source: Path,
    output: Path,
    quote: str
) -> None:

    duration = duration_of(source)
    clip_len = min(CLIP_SECONDS, int(duration))

    if clip_len < 10:
        raise RuntimeError(
            "Durasi sumber terlalu pendek."
        )

    start = random.randint(
        0,
        max(0, int(duration) - clip_len)
    )

    WORK_DIR.mkdir(exist_ok=True)

    # Membersihkan dan membungkus tulisan
    quote = clean_quote(quote)
    wrapped = "\n".join(
        textwrap.wrap(quote, width=25)
    )

    text_file = WORK_DIR / "overlay.txt"
    text_file.write_text(
        wrapped,
        encoding="utf-8"
    )

    # FONT KLASIK SERIF
    serif_bold = (
        "/usr/share/fonts/truetype/dejavu/"
        "DejaVuSerif-Bold.ttf"
    )

    serif_regular = (
        "/usr/share/fonts/truetype/dejavu/"
        "DejaVuSerif.ttf"
    )

    # DESAIN HIJAU EMAS
    vf = (
        "scale=1080:1920:"
        "force_original_aspect_ratio=increase,"
        "crop=1080:1920,"

        # ==========================
        # PAPAN JUDUL
        # ==========================

        "drawbox=x=95:y=170:w=890:h=310:"
        "color=0x061B0D@0.96:t=fill,"

        "drawbox=x=105:y=180:w=870:h=290:"
        "color=0xF5D76E@1:t=5,"

        "drawbox=x=120:y=195:w=840:h=260:"
        "color=0xB88A25@1:t=2,"

        # Judul baris pertama
        f"drawtext=fontfile={serif_bold}:"
        "text='RENUNGAN':"
        "fontcolor=0xFFF1B0:"
        "fontsize=66:"
        "borderw=2:"
        "bordercolor=0x8A5A08:"
        "shadowcolor=black@0.8:"
        "shadowx=3:shadowy=4:"
        "x=(w-text_w)/2:y=230,"

        # Judul baris kedua
        f"drawtext=fontfile={serif_bold}:"
        "text='ISLAMI':"
        "fontcolor=0xFFD700:"
        "fontsize=82:"
        "borderw=2:"
        "bordercolor=0x8A5A08:"
        "shadowcolor=black@0.8:"
        "shadowx=3:shadowy=4:"
        "x=(w-text_w)/2:y=315,"

        # Garis hias judul
        "drawbox=x=280:y=430:w=520:h=4:"
        "color=0xF5D76E@1:t=fill,"

        # ==========================
        # PAPAN KUTIPAN
        # ==========================

        "drawbox=x=55:y=570:w=970:h=700:"
        "color=0x061B0D@0.90:t=fill,"

        "drawbox=x=70:y=585:w=940:h=670:"
        "color=0xF5D76E@1:t=4,"

        "drawbox=x=85:y=600:w=910:h=640:"
        "color=0xB88A25@1:t=2,"

        # Tulisan renungan
        f"drawtext=fontfile={serif_bold}:"
        f"textfile='{text_file.resolve()}':"
        "fontcolor=white:"
        "fontsize=47:"
        "line_spacing=22:"
        "borderw=2:"
        "bordercolor=black@0.75:"
        "shadowcolor=black@0.7:"
        "shadowx=2:shadowy=3:"
        "x=(w-text_w)/2:y=770,"

        # ==========================
        # PAPAN PENUTUP
        # ==========================

        "drawbox=x=90:y=1390:w=900:h=190:"
        "color=0x061B0D@0.96:t=fill,"

        "drawbox=x=102:y=1402:w=876:h=166:"
        "color=0xF5D76E@1:t=4,"

        "drawbox=x=116:y=1416:w=848:h=138:"
        "color=0xB88A25@1:t=2,"

        # Penutup baris pertama
        f"drawtext=fontfile={serif_bold}:"
        "text='Dekatkan Hati':"
        "fontcolor=0xFFF1B0:"
        "fontsize=47:"
        "borderw=2:"
        "bordercolor=0x513500:"
        "x=(w-text_w)/2:y=1435,"

        # Penutup baris kedua
        f"drawtext=fontfile={serif_bold}:"
        "text='Kepada Allah':"
        "fontcolor=0xFFD700:"
        "fontsize=50:"
        "borderw=2:"
        "bordercolor=0x513500:"
        "x=(w-text_w)/2:y=1500"
    )

    run([
        "ffmpeg", "-y",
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
        str(output)
    ])


# ==================================
# PUBLIKASI FACEBOOK
# ==================================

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


# ==================================
# PROGRAM UTAMA
# ==================================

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

    print(
        f"Video sumber: {candidate['page_url']}"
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
            "DRY RUN: video belum diunggah ke Facebook."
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
