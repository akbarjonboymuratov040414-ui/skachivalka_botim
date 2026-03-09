import asyncio
import os
import glob
import logging
from os import getenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    BufferedInputFile,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
import yt_dlp
from dotenv import load_dotenv

# ============================================================
#  SOZLAMALAR — faqat shu joyni o'zgartiring
# ============================================================
load_dotenv()
BOT_TOKEN = getenv("BOT_TOKEN")
MAX_FILE_MB = 50                        # Telegram bepul limit (MB)
SEARCH_LIMIT = 6                        # YouTube qidiruv natijalari soni
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# ─────────────────────── FSM States ──────────────────────────
class UserState(StatesGroup):
    waiting_for_yt_query = State()   # YouTube qidiruv so'zi
    waiting_for_url = State()        # Boshqa platformalar uchun URL


# ─────────────────────── Klaviaturalar ───────────────────────
def platform_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="▶️ YouTube",   callback_data="plat:youtube"),
            InlineKeyboardButton(text="📸 Instagram", callback_data="plat:instagram"),
        ],
        [
            InlineKeyboardButton(text="👥 Facebook",  callback_data="plat:facebook"),
            InlineKeyboardButton(text="📌 Pinterest", callback_data="plat:pinterest"),
        ],
    ])


def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="main_menu")]
    ])


def download_kb(video_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬇️ Yuklab olish", callback_data=f"dl_yt:{video_id}")],
    ])


# ─────────────────────── /start ──────────────────────────────
@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🎬 *Video Yuklovchi Bot*\n\n"
        "Quyidagi platformalardan video yuklay olasiz:\n"
        "• ▶️ YouTube — nom bo'yicha *qidirish + yuklash*\n"
        "• 📸 Instagram — URL orqali yuklash\n"
        "• 👥 Facebook — URL orqali yuklash\n"
        "• 📌 Pinterest — URL orqali yuklash\n\n"
        "👇 Platformani tanlang:",
        reply_markup=platform_kb(),
        parse_mode="Markdown",
    )


@dp.message(Command("menu"))
async def cmd_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🏠 *Bosh menyu* — platformani tanlang:",
        reply_markup=platform_kb(),
        parse_mode="Markdown",
    )


# ─────────────────────── Platform tanlash ────────────────────
@dp.callback_query(F.data == "main_menu")
async def back_to_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    await cb.message.edit_text(
        "🏠 *Bosh menyu* — platformani tanlang:",
        reply_markup=platform_kb(),
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("plat:"))
async def platform_chosen(cb: CallbackQuery, state: FSMContext):
    platform = cb.data.split(":")[1]
    await state.update_data(platform=platform)
    await cb.answer()

    if platform == "youtube":
        await state.set_state(UserState.waiting_for_yt_query)
        await cb.message.edit_text(
            "🔍 *YouTube qidiruv*\n\n"
            "Video nomini yozing (masalan: *Dua Lipa Levitating*):",
            parse_mode="Markdown",
        )
    else:
        icons = {"instagram": "📸", "facebook": "👥", "pinterest": "📌"}
        icon = icons.get(platform, "🔗")
        await state.set_state(UserState.waiting_for_url)
        await cb.message.edit_text(
            f"{icon} *{platform.capitalize()}*\n\n"
            f"Video havolasini (URL) yuboring.\n\n"
            f"_Misol: https://www.{platform}.com/..._",
            parse_mode="Markdown",
            reply_markup=back_kb(),
        )


# ─────────────────────── YouTube qidiruv (yt-dlp orqali) ─────
def yt_search_sync(query: str, limit: int) -> list:
    """yt-dlp ytsearch orqali YouTube dan qidiradi."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,   # faqat metadata, video yuklamaydi
        "skip_download": True,
    }
    search_url = f"ytsearch{limit}:{query}"
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(search_url, download=False)
    return info.get("entries", []) if info else []


@dp.message(UserState.waiting_for_yt_query)
async def yt_search(message: types.Message, state: FSMContext):
    query = message.text.strip()
    if not query:
        await message.answer("❗ Iltimos, qidiruv so'zini kiriting.")
        return

    loading = await message.answer("🔍 Qidirilmoqda...")

    try:
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(
            None, yt_search_sync, query, SEARCH_LIMIT
        )
    except Exception as e:
        logger.error(f"YouTube search error: {e}")
        await loading.edit_text(
            "❌ YouTube qidiruvda xatolik yuz berdi.\nQayta urinib ko'ring.",
            reply_markup=back_kb(),
        )
        return

    # None bo'lgan yozuvlarni chiqarib tashlash
    results = [r for r in results if r and r.get("id")]

    if not results:
        await loading.edit_text(
            "😔 Hech narsa topilmadi. Boshqacha so'z bilan qidiring.",
            reply_markup=back_kb(),
        )
        return

    await loading.delete()

    await message.answer(
        f"✅ *«{query}»* bo'yicha {len(results)} ta natija topildi:\n\n"
        "👇 Kerakli videoni tanlang va *⬇️ Yuklab olish* tugmasini bosing:",
        parse_mode="Markdown",
    )

    for vid in results:
        vid_id   = vid.get("id", "")
        title    = vid.get("title") or "Nomsiz"
        channel  = vid.get("uploader") or vid.get("channel") or "?"
        duration = vid.get("duration")  # soniyada
        thumb    = vid.get("thumbnail") or f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"

        # Davomiylikni formatlash
        if duration:
            mins, secs = divmod(int(duration), 60)
            hrs, mins  = divmod(mins, 60)
            dur_str = f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins}:{secs:02d}"
        else:
            dur_str = "?"

        caption = (
            f"🎬 *{title}*\n"
            f"👤 {channel}\n"
            f"⏱ {dur_str}"
        )

        kb = download_kb(vid_id)

        try:
            await message.answer_photo(
                photo=thumb,
                caption=caption,
                reply_markup=kb,
                parse_mode="Markdown",
            )
        except Exception:
            await message.answer(caption, reply_markup=kb, parse_mode="Markdown")

    await message.answer(
        "💡 Yangi qidiruv uchun so'z yozing yoki:",
        reply_markup=back_kb(),
    )


# ─────────────────────── YouTube yuklash ─────────────────────
def yt_download_sync(url: str, tmp_base: str) -> dict:
    """
    Videoni yuklab, {'title': ..., 'filepath': ...} qaytaradi.
    ffmpeg bo'lsa yaxshi sifat, bo'lmasa ham ishlaydi.
    """
    # Avval ffmpeg borligini tekshiramiz
    import shutil
    has_ffmpeg = shutil.which("ffmpeg") is not None

    if has_ffmpeg:
        fmt = (
            f"bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]"
            f"/bestvideo[ext=mp4][height<=480]+bestaudio[ext=m4a]"
            f"/best[ext=mp4]/best"
        )
    else:
        # ffmpeg yo'q — faqat tayyor mp4 formatlarni yuklaymiz
        fmt = (
            f"best[ext=mp4][height<=720]"
            f"/best[ext=mp4][height<=480]"
            f"/best[ext=mp4]"
            f"/best"
        )

    ydl_opts = {
        "format": fmt,
        "outtmpl": tmp_base + ".%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    if has_ffmpeg:
        ydl_opts["merge_output_format"] = "mp4"

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = info.get("title", "Video")

    # Yuklab olingan faylni topamiz
    files = glob.glob(tmp_base + ".*")
    if not files:
        raise FileNotFoundError("Fayl yuklanmadi")

    return {"title": title, "filepath": files[0]}


@dp.callback_query(F.data.startswith("dl_yt:"))
async def yt_download(cb: CallbackQuery):
    video_id = cb.data.split(":")[1]
    url = f"https://www.youtube.com/watch?v={video_id}"

    await cb.answer("⏳ Yuklanmoqda...", show_alert=False)
    status = await cb.message.answer(
        "⏳ Video yuklanmoqda, iltimos kuting...\n"
        "_(Bu bir necha daqiqa olishi mumkin)_",
        parse_mode="Markdown",
    )

    tmp_base = f"/tmp/yt_{video_id}"
    # Eski fayllarni tozalash
    for old in glob.glob(tmp_base + ".*"):
        try:
            os.remove(old)
        except Exception:
            pass

    try:
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None, yt_download_sync, url, tmp_base
        )
        title    = result["title"]
        filepath = result["filepath"]

        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        logger.info(f"Yuklab olindi: {title} | {size_mb:.1f} MB")

        if size_mb > MAX_FILE_MB:
            await status.edit_text(
                f"❌ Video hajmi *{size_mb:.1f} MB* — Telegram {MAX_FILE_MB} MB dan kattasini qabul qilmaydi.\n"
                "Qisqaroq yoki pastroq sifatli video tanlang.",
                reply_markup=back_kb(),
                parse_mode="Markdown",
            )
            os.remove(filepath)
            return

        await status.edit_text("📤 Video yuborilmoqda...")

        with open(filepath, "rb") as f:
            video_data = f.read()

        # Fayl nomidagi maxsus belgilarni tozalash
        safe_title = "".join(c for c in title if c.isalnum() or c in " _-")[:50] or "video"

        await cb.message.answer_video(
            video=BufferedInputFile(video_data, filename=f"{safe_title}.mp4"),
            caption=f"✅ *{title[:200]}*",
            parse_mode="Markdown",
            supports_streaming=True,
        )
        os.remove(filepath)
        await status.delete()

        await cb.message.answer(
            "🎉 Muvaffaqiyatli yuklandi!\n\nYana qidirmoqchimisiz?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔍 Yangi qidiruv", callback_data="plat:youtube")],
                [InlineKeyboardButton(text="🏠 Bosh menyu",   callback_data="main_menu")],
            ]),
        )

    except yt_dlp.utils.DownloadError as e:
        err = str(e)
        logger.error(f"yt-dlp download error: {err}")
        if "Private video" in err:
            msg = "❌ Bu video xususiy (private)."
        elif "age" in err.lower():
            msg = "❌ Bu video yosh cheklovi bilan himoyalangan."
        elif "copyright" in err.lower():
            msg = "❌ Bu video mualliflik huquqi bilan himoyalangan."
        elif "unavailable" in err.lower():
            msg = "❌ Bu video mavjud emas yoki o'chirilgan."
        else:
            msg = f"❌ Yuklab bo'lmadi.\n`{err[:200]}`"
        await status.edit_text(msg, reply_markup=back_kb(), parse_mode="Markdown")

    except FileNotFoundError:
        await status.edit_text(
            "❌ Fayl yuklanmadi. Qayta urinib ko'ring.",
            reply_markup=back_kb(),
        )

    except Exception as e:
        logger.error(f"Unexpected download error: {e}")
        await status.edit_text(
            f"❌ Kutilmagan xatolik:\n`{str(e)[:300]}`",
            reply_markup=back_kb(),
            parse_mode="Markdown",
        )

    finally:
        # Har qanday holatda eski fayllarni tozalash
        for f in glob.glob(tmp_base + ".*"):
            try:
                os.remove(f)
            except Exception:
                pass


# ─────────────────────── URL orqali yuklash ──────────────────
PLATFORM_DOMAINS = {
    "instagram": ["instagram.com", "instagr.am"],
    "facebook":  ["facebook.com", "fb.watch", "fb.com", "m.facebook.com"],
    "pinterest": ["pinterest.com", "pin.it", "pinterest.ru", "pinterest.co.uk",
                  "pinterest.ca", "pinterest.de", "pinterest.fr", "pinterest.com.au"],
}


def pinterest_get_video_url(pin_url: str) -> tuple:
    """
    Pinterest sahifasini to'g'ridan-to'g'ri parse qilib video URL va title oladi.
    (title, video_url) qaytaradi.
    """
    import urllib.request
    import json
    import re

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    req = urllib.request.Request(pin_url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode("utf-8", errors="ignore")

    # 1-usul: JSON ma'lumotlaridan video URL ni topish
    # Pinterest sahifada <script id="__PWS_DATA__"> yoki window.__PDS__ ichida saqlaydi
    video_url = None
    title     = "Pinterest Video"

    # __PWS_DATA__ dan qidirish
    pws_match = re.search(r'<script id="__PWS_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
    if pws_match:
        try:
            data = json.loads(pws_match.group(1))
            # Ichki strukturani qazish
            props = data.get("props", {})
            page_props = props.get("pageProps", {})
            pin_data = (
                page_props.get("pins", [{}])[0]
                if page_props.get("pins")
                else page_props.get("pin", {})
            )

            # title
            title = pin_data.get("title") or pin_data.get("description") or title

            # video URL
            videos = pin_data.get("videos", {})
            if videos:
                vlist = videos.get("video_list", {})
                # Eng yaxshi sifatni olish
                for key in ["V_720P", "V_480P", "V_360P", "V_HLSV4", "V_EXP7"]:
                    if key in vlist and vlist[key].get("url"):
                        video_url = vlist[key]["url"]
                        break
                if not video_url:
                    # Birinchi mavjud URL
                    for v in vlist.values():
                        if isinstance(v, dict) and v.get("url"):
                            video_url = v["url"]
                            break
        except Exception as e:
            logger.warning(f"Pinterest PWS_DATA parse error: {e}")

    # 2-usul: pinimg.com to'g'ridan URL qidirish
    if not video_url:
        patterns = [
            r'"url"\s*:\s*"(https://v\.pinimg\.com/[^"]+\.mp4[^"]*)"',
            r'(https://v\.pinimg\.com/videos/[^"\'>\s]+\.mp4)',
            r'"contentUrl"\s*:\s*"(https://[^"]+\.mp4[^"]*)"',
            r'v\.pinimg\.com[^"\'>\s]*720p[^"\'>\s]*\.mp4',
            r'v\.pinimg\.com[^"\'>\s]*\.mp4',
        ]
        for pat in patterns:
            m = re.search(pat, html)
            if m:
                video_url = m.group(1) if m.lastindex else m.group(0)
                # URL tozalash
                video_url = video_url.strip().rstrip("\\")
                break

    # 3-usul: ld+json schema dan
    if not video_url:
        for ld_match in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL):
            try:
                ld = json.loads(ld_match.group(1))
                cu = ld.get("contentUrl") or ld.get("url")
                if cu and ("pinimg" in cu or ".mp4" in cu):
                    video_url = cu
                    title = ld.get("name") or ld.get("description") or title
                    break
            except Exception:
                continue

    if not video_url:
        raise ValueError("Pinterest sahifasidan video URL topilmadi")

    return title, video_url


def pinterest_download_direct(pin_url: str, tmp_base: str) -> dict:
    """Pinterest videoni to'g'ridan yuklab oladi."""
    import urllib.request

    title, video_url = pinterest_get_video_url(pin_url)

    # HLS (.m3u8) bo'lsa yt-dlp orqali yuklaymiz
    if ".m3u8" in video_url or "hls" in video_url.lower():
        ydl_opts = {
            "format": "best[ext=mp4]/best",
            "outtmpl": tmp_base + ".%(ext)s",
            "quiet": True,
            "no_warnings": True,
            "nocheckcertificate": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])
    else:
        # To'g'ridan mp4 yuklaymiz
        filepath = tmp_base + ".mp4"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.pinterest.com/",
        }
        req = urllib.request.Request(video_url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            with open(filepath, "wb") as f:
                while True:
                    chunk = resp.read(1024 * 64)
                    if not chunk:
                        break
                    f.write(chunk)

    # Faylni topish
    mp4_files = glob.glob(tmp_base + ".mp4")
    all_files  = [f for f in glob.glob(tmp_base + ".*") if not f.endswith(".part")]
    filepath = mp4_files[0] if mp4_files else (all_files[0] if all_files else None)

    if not filepath or not os.path.exists(filepath):
        raise FileNotFoundError("Pinterest fayl yuklanmadi")

    return {"title": title[:80], "filepath": filepath}


def url_download_sync(url: str, tmp_base: str, platform: str) -> dict:
    """
    Instagram, Facebook, Pinterest va boshqa platformalardan video yuklab,
    {'title': ..., 'filepath': ...} qaytaradi.
    """
    import shutil
    has_ffmpeg = shutil.which("ffmpeg") is not None

    # Pinterest — maxsus direct scraper
    if platform == "pinterest":
        # URL tozalash
        if "?" in url:
            url = url.split("?")[0]

        # Avval to'g'ridan scrape qilishga urinish
        try:
            return pinterest_download_direct(url, tmp_base)
        except Exception as e:
            logger.warning(f"Pinterest direct scrape ishlamadi: {e}, yt-dlp ga o'tamiz...")
            # Fallback: yt-dlp
            for old in glob.glob(tmp_base + ".*"):
                try:
                    os.remove(old)
                except Exception:
                    pass

    # Umumiy sozlamalar (Instagram, Facebook va boshqalar)
    common_opts = {
        "outtmpl": tmp_base + ".%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "nocheckcertificate": True,
        "socket_timeout": 30,
        "retries": 3,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
    }

    format_list = ["best[ext=mp4]/best", "best"]
    info = None
    last_error = None

    for fmt in format_list:
        for old in glob.glob(tmp_base + ".*"):
            try:
                os.remove(old)
            except Exception:
                pass

        ydl_opts = {**common_opts, "format": fmt}
        if has_ffmpeg:
            ydl_opts["merge_output_format"] = "mp4"

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
            last_error = None
            break
        except yt_dlp.utils.DownloadError as e:
            last_error = e
            logger.warning(f"[{platform}] Format '{fmt}' ishlamadi: {e}")
            continue

    if last_error:
        raise last_error
    if info is None:
        raise FileNotFoundError("Ma'lumot olinmadi")

    title = (
        info.get("title")
        or info.get("description", "")[:60]
        or info.get("id")
        or "Video"
    )
    title = title.strip()[:80]

    mp4_files = glob.glob(tmp_base + ".mp4")
    all_files  = [f for f in glob.glob(tmp_base + ".*") if not f.endswith(".part")]
    filepath = mp4_files[0] if mp4_files else (all_files[0] if all_files else None)

    if not filepath or not os.path.exists(filepath):
        raise FileNotFoundError("Fayl yuklanmadi")

    if not filepath.endswith(".mp4") and has_ffmpeg:
        mp4_path = tmp_base + "_out.mp4"
        ret = os.system(f'ffmpeg -i "{filepath}" -c copy "{mp4_path}" -y -loglevel quiet')
        if ret == 0 and os.path.exists(mp4_path):
            os.remove(filepath)
            filepath = mp4_path

    return {"title": title, "filepath": filepath}



@dp.message(UserState.waiting_for_url)
async def url_download(message: types.Message, state: FSMContext):
    url = message.text.strip()
    data = await state.get_data()
    platform = data.get("platform", "")

    # URL tekshirish
    if not url.startswith("http"):
        await message.answer(
            "❗ To'g'ri URL kiriting (https:// bilan boshlanishi kerak).",
            reply_markup=back_kb(),
        )
        return

    domains = PLATFORM_DOMAINS.get(platform, [])
    if domains and not any(d in url for d in domains):
        await message.answer(
            f"❗ Bu *{platform.capitalize()}* havolasi emas.\n"
            "To'g'ri URL yuboring.",
            parse_mode="Markdown",
            reply_markup=back_kb(),
        )
        return

    icons = {"instagram": "📸", "facebook": "👥", "pinterest": "📌"}
    icon  = icons.get(platform, "🎬")

    status = await message.answer(
        f"{icon} Video yuklanmoqda, iltimos kuting...\n"
        "_(Bu bir necha soniya olishi mumkin)_",
        parse_mode="Markdown",
    )

    user_id  = message.from_user.id
    tmp_base = f"/tmp/vid_{platform}_{user_id}"

    # Eski fayllarni tozalash
    for old in glob.glob(tmp_base + ".*"):
        try:
            os.remove(old)
        except Exception:
            pass

    try:
        loop   = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None, url_download_sync, url, tmp_base, platform
        )
        title    = result["title"]
        filepath = result["filepath"]

        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        logger.info(f"[{platform}] Yuklab olindi: {title} | {size_mb:.1f} MB")

        if size_mb > MAX_FILE_MB:
            await status.edit_text(
                f"❌ Video hajmi *{size_mb:.1f} MB* — Telegram {MAX_FILE_MB} MB dan kattasini qabul qilmaydi.",
                reply_markup=back_kb(),
                parse_mode="Markdown",
            )
            os.remove(filepath)
            return

        await status.edit_text("📤 Video yuborilmoqda...")

        with open(filepath, "rb") as f:
            video_data = f.read()

        safe_title = "".join(c for c in title if c.isalnum() or c in " _-")[:50] or "video"

        await message.answer_video(
            video=BufferedInputFile(video_data, filename=f"{safe_title}.mp4"),
            caption=f"{icon} *{title}*",
            parse_mode="Markdown",
            supports_streaming=True,
        )
        os.remove(filepath)
        await status.delete()

        await message.answer(
            "✅ Muvaffaqiyatli yuklandi!\n\nYana video yuklamoqchimisiz?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔁 Yana shu platformadan", callback_data=f"plat:{platform}")],
                [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="main_menu")],
            ]),
        )

    except yt_dlp.utils.DownloadError as e:
        err = str(e)
        logger.error(f"[{platform}] DownloadError: {err}")

        if "private" in err.lower() or "login_required" in err.lower():
            msg = (
                f"❌ Bu post *xususiy (private)* yoki login talab qiladi.\n\n"
                f"💡 Faqat *ochiq (public)* postlarni yuklab olish mumkin."
            )
        elif "not a video" in err.lower() or "no video" in err.lower():
            msg = "❌ Bu havola video emas (rasm yoki boshqa kontent bo'lishi mumkin)."
        elif "404" in err or "not found" in err.lower():
            msg = "❌ Post topilmadi. URL to'g'riligini tekshiring."
        elif "instagram" in err.lower() and ("rate" in err.lower() or "429" in err):
            msg = "❌ Instagram so'rovlar soni chekladi. Bir oz kutib qayta urining."
        else:
            msg = f"❌ Yuklab bo'lmadi.\n\n`{err[:250]}`"

        await status.edit_text(msg, reply_markup=back_kb(), parse_mode="Markdown")

    except FileNotFoundError:
        await status.edit_text(
            "❌ Fayl yuklanmadi.\n\n"
            "💡 Ehtimol bu post video emas yoki havola noto'g'ri.",
            reply_markup=back_kb(),
        )

    except Exception as e:
        logger.error(f"[{platform}] Unexpected error: {e}")
        await status.edit_text(
            f"❌ Kutilmagan xatolik:\n`{str(e)[:300]}`",
            reply_markup=back_kb(),
            parse_mode="Markdown",
        )

    finally:
        for f in glob.glob(tmp_base + ".*"):
            try:
                os.remove(f)
            except Exception:
                pass


# ─────────────────────── Noma'lum xabarlar ───────────────────
@dp.message()
async def unknown_message(message: types.Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is None:
        await message.answer(
            "❓ Men tushunmadim.\n/start buyrug'ini yuboring.",
            reply_markup=back_kb(),
        )


# ─────────────────────── Bot ishga tushirish ─────────────────
async def main():
    logger.info("Bot ishga tushmoqda...")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())