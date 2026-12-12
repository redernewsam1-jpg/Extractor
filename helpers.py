import asyncio
import logging
import re
from base64 import b64decode
from typing import Dict, Optional, Tuple
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from pyrogram import Client
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message

from config import auth_users

_ACTIVE_LISTENERS: Dict[Tuple[int, int], asyncio.Future] = {}


def is_authorized(user_id: int) -> bool:
    return bool(auth_users and user_id in auth_users)


async def _handle_listener_message(client: Client, message: Message):
    if not message.from_user or not message.chat:
        return
    key = (message.chat.id, message.from_user.id)
    fut = _ACTIVE_LISTENERS.get(key)
    if fut and not fut.done():
        fut.set_result(message)
        message.stop_propagation()


def setup_listener(bot: Client):
    if not getattr(bot, "_native_listener_ready", False):
        bot.add_handler(MessageHandler(_handle_listener_message), group=-1)
        setattr(bot, "_native_listener_ready", True)


async def ask_user(bot: Client, m: Message, editable: Message, text: str, user_id: int, timeout: int = 120) -> Optional[str]:
    setup_listener(bot)
    await editable.edit(text)
    key = (m.chat.id, user_id)

    old_fut = _ACTIVE_LISTENERS.get(key)
    if old_fut and not old_fut.done():
        old_fut.cancel()

    loop = asyncio.get_running_loop()
    fut: asyncio.Future = loop.create_future()
    _ACTIVE_LISTENERS[key] = fut

    try:
        msg: Message = await asyncio.wait_for(fut, timeout=timeout)
        val = (msg.text or "").strip()
        try:
            await msg.delete(True)
        except Exception:
            pass
        return val
    except asyncio.TimeoutError:
        await editable.edit("**Timeout! You took too long to respond.**")
        return None
    except asyncio.CancelledError:
        return None
    except Exception as e:
        logging.exception("Error during input listener:")
        await editable.edit(f"**Error:** `{e}`")
        return None
    finally:
        if _ACTIVE_LISTENERS.get(key) is fut:
            _ACTIVE_LISTENERS.pop(key, None)


def extract_url_from_video_details(item: Dict) -> str:
    v_details = item.get("videoDetails") or {}
    url = (
        v_details.get("videoUrl") or v_details.get("embedCode") or v_details.get("mediaUrl") or
        v_details.get("streamUrl") or v_details.get("hlsUrl") or v_details.get("mpdUrl") or
        v_details.get("downloadUrl") or v_details.get("url") or v_details.get("fileUrl") or
        item.get("videoUrl") or item.get("mediaUrl") or item.get("streamUrl") or
        item.get("hlsUrl") or item.get("mpdUrl") or item.get("url") or ""
    )
    if url and ("<" in url or "iframe" in url.lower() or "src=" in url.lower()):
        match = re.search(r'src=["\'](https?://[^"\']+)["\']', url)
        if match:
            return match.group(1)
        match_any = re.search(r'https?://[^"\'\s<>]+', url)
        return match_any.group(0) if match_any else url
    return url


def appx_decrypt(enc: str) -> str:
    if not enc:
        return ""
    try:
        enc_bytes = b64decode(enc.split(":")[0])
        if not enc_bytes:
            return ""
        key = b"638udh3829162018"
        iv = b"fedcba9876543210"
        cipher = AES.new(key, AES.MODE_CBC, iv)
        return unpad(cipher.decrypt(enc_bytes), AES.block_size).decode("utf-8")
    except Exception:
        return ""
