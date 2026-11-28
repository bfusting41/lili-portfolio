"""
Platform check: confirms the site can read Lili's YouTube and TikTok, and prints what it finds.
It saves nothing and changes nothing on the site. Run it from GitHub: Actions -> "Platform check" -> Run workflow.

Secrets it uses (repo Settings -> Secrets and variables -> Actions):
  YT_API_KEY            Google API key with "YouTube Data API v3" enabled
  YT_HANDLE             her channel handle, e.g. Lilimagana19
  TIKTOK_CLIENT_KEY     from her TikTok developer app
  TIKTOK_CLIENT_SECRET  from her TikTok developer app
  TIKTOK_REFRESH_TOKEN  from the one-time TikTok sign-in (tiktok_token.py)
Any platform whose secrets are missing is skipped with a note.
"""

import os
import re
import sys

import requests

ok = True


def env(name):
    return os.environ.get(name, "").strip()


def iso_seconds(d):
    """YouTube durations look like PT1M5S -> 65 seconds."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    days, h, mi, s = (int(x or 0) for x in m.groups())
    return days * 86400 + h * 3600 + mi * 60 + s


# ---------------- YouTube ----------------
print("=== YouTube ===")
key, handle = env("YT_API_KEY"), env("YT_HANDLE").lstrip("@")
if not (key and handle):
    print("  skipped: add the YT_API_KEY and YT_HANDLE secrets")
else:
    YT = "https://www.googleapis.com/youtube/v3"
    r = requests.get(f"{YT}/channels", params={"part": "snippet,statistics,contentDetails", "forHandle": handle, "key": key}, timeout=30).json()
    if "error" in r:
        ok = False
        print(f"  ! YouTube said: {r['error'].get('message')}")
    elif not r.get("items"):
        ok = False
        print(f"  ! no channel found for @{handle}")
    else:
        ch = r["items"][0]
        st = ch["statistics"]
        print(f"  channel: {ch['snippet']['title']} (@{handle})")
        print(f"  subscribers: {int(st.get('subscriberCount', 0)):,}{' (hidden by the channel)' if st.get('hiddenSubscriberCount') else ' (YouTube rounds this)'}")
        print(f"  total views: {int(st.get('viewCount', 0)):,}   videos: {int(st.get('videoCount', 0)):,}")
        uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, page = [], None
        while True:
            pl = requests.get(f"{YT}/playlistItems", params={"part": "contentDetails", "playlistId": uploads, "maxResults": 50,
                                                           "key": key, **({"pageToken": page} if page else {})}, timeout=30).json()
            ids += [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
            page = pl.get("nextPageToken")
            if not page:
                break
        vids = []
        for i in range(0, len(ids), 50):
            vr = requests.get(f"{YT}/videos", params={"part": "snippet,statistics,contentDetails", "id": ",".join(ids[i:i + 50]), "key": key}, timeout=30).json()
            vids += vr.get("items", [])
        shorts = [v for v in vids if iso_seconds(v["contentDetails"].get("duration")) <= 180]
        print(f"  videos read: {len(vids)} ({len(shorts)} short, {len(vids) - len(shorts)} long)")
        for v in sorted(vids, key=lambda v: int(v["statistics"].get("viewCount", 0)), reverse=True)[:5]:
            s = v["statistics"]
            print(f"    {int(s.get('viewCount', 0)):>9,} views · {int(s.get('likeCount', 0)):,} likes · "
                  f"https://www.youtube.com/watch?v={v['id']}  — {v['snippet']['title'][:50]}")

# ---------------- TikTok ----------------
print("\n=== TikTok ===")
ck, cs, rt = env("TIKTOK_CLIENT_KEY"), env("TIKTOK_CLIENT_SECRET"), env("TIKTOK_REFRESH_TOKEN")
if not (ck and cs and rt):
    print("  skipped: add the TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET and TIKTOK_REFRESH_TOKEN secrets")
else:
    TT = "https://open.tiktokapis.com/v2"
    tok = requests.post(f"{TT}/oauth/token/", headers={"Content-Type": "application/x-www-form-urlencoded"},
                        data={"client_key": ck, "client_secret": cs, "grant_type": "refresh_token", "refresh_token": rt}, timeout=30).json()
    at = tok.get("access_token")
    if not at:
        ok = False
        print(f"  ! TikTok sign-in didn't work: {tok.get('error_description') or tok.get('error') or tok}")
    else:
        print(f"  connected · permissions granted: {tok.get('scope')}")
        if tok.get("refresh_token") and tok["refresh_token"] != rt:
            print("  note: TikTok issued a new refresh token; the daily script will store it automatically")
        print(f"  sign-in stays valid for about {int(tok.get('refresh_expires_in', 0)) // 86400} more days")
        H = {"Authorization": f"Bearer {at}"}
        u = requests.get(f"{TT}/user/info/", headers=H, timeout=30, params={
            "fields": "open_id,display_name,username,follower_count,following_count,likes_count,video_count"}).json()
        if (u.get("error") or {}).get("code", "ok") != "ok":
            ok = False
            print(f"  ! profile: {u['error'].get('message')}")
        else:
            usr = u["data"]["user"]
            print(f"  account: {usr.get('display_name')} (@{usr.get('username')})")
            print(f"  followers: {usr.get('follower_count', 0):,}   likes: {usr.get('likes_count', 0):,}   videos: {usr.get('video_count', 0):,}")
        videos, cursor = [], None
        for _ in range(10):  # up to 200 videos for the check
            body = {"max_count": 20, **({"cursor": cursor} if cursor else {})}
            vr = requests.post(f"{TT}/video/list/", headers={**H, "Content-Type": "application/json"}, json=body, timeout=30, params={
                "fields": "id,title,video_description,duration,cover_image_url,share_url,embed_link,view_count,like_count,comment_count,share_count,create_time"}).json()
            if (vr.get("error") or {}).get("code", "ok") != "ok":
                ok = False
                print(f"  ! videos: {vr['error'].get('message')}")
                break
            d = vr.get("data", {})
            videos += d.get("videos", [])
            cursor = d.get("cursor")
            if not d.get("has_more"):
                break
        if videos:
            print(f"  videos read: {len(videos)}")
            for v in sorted(videos, key=lambda v: v.get("view_count", 0), reverse=True)[:5]:
                print(f"    {v.get('view_count', 0):>9,} views · {v.get('like_count', 0):,} likes · {v.get('share_url')}  — {(v.get('title') or v.get('video_description') or '')[:50]}")

print("\nAll good." if ok else "\nSomething needs attention (see the ! lines above).")
sys.exit(0 if ok else 1)
