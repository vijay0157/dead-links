import concurrent.futures
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone

PLAYLIST_URL = "https://raw.githubusercontent.com/vijay0157/movies-playlist/main/playlist.m3u"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
MAX_WORKERS = 12


def fetch_text(url: str, referer: str | None = None, timeout: int = 15) -> str:
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse_1080p_entries(m3u_text: str) -> list[dict]:
    entries = []
    lines = [l.strip() for l in m3u_text.splitlines() if l.strip()]
    cur_meta = None
    for line in lines:
        if line.startswith("#EXTINF:"):
            cur_meta = line
        elif line.startswith(("http://", "https://")) and cur_meta:
            title = cur_meta.split(",", 1)[1].strip() if "," in cur_meta else "Movie"
            logo_m = re.search(r'tvg-logo="([^"]*)"', cur_meta)
            logo = logo_m.group(1) if logo_m else ""
            qual_m = re.search(r'qualities="([^"]*)"', cur_meta)
            qual_str = qual_m.group(1) if qual_m else ""

            urls_1080 = []
            if qual_str:
                parts = qual_str.split("|")
                for i in range(0, len(parts) - 1, 2):
                    q_label = parts[i].strip()
                    q_url = parts[i + 1].strip().replace("/drive/", "/cloud/")
                    if "1080" in q_label and "filesdl.in" in q_url.lower():
                        urls_1080.append((q_label, q_url))

            if urls_1080:
                # Prefer 1080p HEVC first; if not available, keep other 1080p links
                urls_1080.sort(key=lambda x: (0 if "hevc" in x[0].lower() else 1))
                entries.append({
                    "title": title,
                    "urls_1080": urls_1080,
                    "logo": logo,
                    "qualities": qual_str,
                    "main_url": line.replace("/drive/", "/cloud/"),
                })
            cur_meta = None
        else:
            if not line.startswith("#"):
                cur_meta = None
    return entries


def parse_size_gb(html: str) -> tuple[str, float]:
    m = re.search(r'Size:\s*([0-9]+(?:\.[0-9]+)?)\s*(TB|GB|MB)', html, re.I) or re.search(
        r'\(([0-9]+(?:\.[0-9]+)?)\s*(TB|GB|MB)\)', html, re.I
    )
    if not m:
        return "", 0.0
    val = float(m.group(1))
    unit = m.group(2).upper()
    if unit == "TB":
        gb = val * 1024.0
    elif unit == "MB":
        gb = val / 1024.0
    else:
        gb = val
    return f"{m.group(1)} {unit}", round(gb, 3)


def check_entry(entry: dict) -> dict | None:
    live_pages = []
    for q_label, cloud_url in entry["urls_1080"]:
        try:
            html = fetch_text(cloud_url, timeout=15)
        except Exception:
            continue

        if re.search(r'https?://[^"\'\s<>]*r2\.cloudflarestorage\.com[^"\'\s<>]*', html, re.I):
            return None

        hc_m = re.search(r'href=["\'](https?://[^"\']*hubcloud[^"\']+)["\']', html, re.I)
        if hc_m:
            hc_url = hc_m.group(1).replace("&amp;", "&")
            try:
                h1 = fetch_text(hc_url, timeout=15)
                gm = re.search(r"var\s+url\s*=\s*['\"]([^'\"]+)['\"]", h1) or re.search(
                    r'href=["\'](https?://[^"\']*gamerxyt[^"\']+)["\']', h1, re.I
                )
                if gm:
                    h2 = fetch_text(gm.group(1).replace("&amp;", "&"), referer=hc_url, timeout=15)
                    if re.search(r'r2\.cloudflarestorage\.com', h2, re.I):
                        return None
            except Exception:
                pass

        available = []
        if re.search(r'fuckingfast\.net/', html, re.I):
            available.append("FuckingFast")
        if re.search(r'pixeldrain|iwebp\.store', html, re.I):
            available.append("Pixeldrain")
        if re.search(r'zdownload\.php', html, re.I):
            available.append("10Gbps")
        if re.search(r'\.r2\.dev/', html, re.I):
            available.append("CloudDirect")
        if re.search(r'gdflix', html, re.I):
            available.append("GDFlix")
        if re.search(r'gofile\.io', html, re.I):
            available.append("GoFile")
        if re.search(r'drivenext', html, re.I):
            available.append("Drivenext")
        size_text, size_gb = parse_size_gb(html)
        live_pages.append((q_label, cloud_url, available, size_text, size_gb))

    if not live_pages:
        return None

    best_q, best_url, best_avail, best_size_text, best_size_gb = live_pages[0]
    return {
        "title": entry["title"],
        "quality": best_q,
        "cloud_url": best_url,
        "logo": entry["logo"],
        "qualities": entry["qualities"],
        "size": best_size_text,
        "size_gb": best_size_gb,
        "status": "missing_fsl",
        "available_servers": best_avail,
    }


def main() -> int:
    print(f"Fetching playlist: {PLAYLIST_URL}")
    m3u_text = fetch_text(PLAYLIST_URL, timeout=25)
    entries = parse_1080p_entries(m3u_text)
    print(f"Found {len(entries)} 1080p entries to check...")

    missing = []
    checked = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for res in ex.map(check_entry, entries):
            checked += 1
            if checked % 200 == 0:
                print(f"Progress: {checked}/{len(entries)} checked | missing={len(missing)}")
            if res is not None:
                missing.append(res)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    total_gb = round(sum(item.get("size_gb", 0.0) for item in missing), 2)
    total_tb = round(total_gb / 1024.0, 2)
    sized_count = sum(1 for item in missing if item.get("size_gb", 0.0) > 0)

    with open("missing_1080p.json", "w", encoding="utf-8") as jf:
        json.dump(
            {
                "updated_at": now_iso,
                "total_1080p_checked": len(entries),
                "missing_count": len(missing),
                "sized_count": sized_count,
                "total_size_gb": total_gb,
                "total_size_tb": total_tb,
                "items": missing,
            },
            jf,
            indent=2,
            ensure_ascii=False,
        )

    with open("missing_1080p.txt", "w", encoding="utf-8") as tf:
        tf.write(f"# 1080p Movies Missing FSL Server ({len(missing)} / {len(entries)})\n")
        tf.write(f"# Total Size ({sized_count} with size): {total_gb} GB ({total_tb} TB)\n")
        tf.write(f"# Updated: {now_iso}\n\n")
        for item in missing:
            srv = ", ".join(item["available_servers"]) if item["available_servers"] else item["status"]
            sz_part = f" | {item['size']}" if item.get("size") else ""
            tf.write(f"{item['title']} [{item['quality']}{sz_part}]\n  {item['cloud_url']}  ({srv})\n")

    with open("missing_1080p.m3u", "w", encoding="utf-8") as mf:
        mf.write("#EXTM3U\n")
        mf.write(f"# Total: {len(missing)} movies | Size: {total_gb} GB ({total_tb} TB)\n")
        for item in missing:
            mf.write(f'#EXTINF:-1 tvg-logo="{item["logo"]}" group-title="{item["quality"]}" ,{item["title"]}\n')
            mf.write(f'{item["cloud_url"]}\n')

    print(f"Done! {len(missing)} / {len(entries)} 1080p links missing FSL Server | Total Size: {total_gb} GB ({total_tb} TB).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
