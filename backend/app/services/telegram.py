from __future__ import annotations

import logging
import secrets
import string
import uuid
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.base import utcnow
from app.models.business import Business
from app.models.film import TelegramLink, TelegramState
from app.models.user import User

log = logging.getLogger(__name__)

# httpx logs full request URLs at INFO, and the Telegram URL contains the bot token.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

CODE_ALPHABET = string.ascii_uppercase + string.digits
CODE_LENGTH = 8
CODE_TTL = timedelta(minutes=30)
LINKED_REPLY = "Tersambung ✅ Pengingat Film Sirah akan dikirim ke sini."
_GET_CODE = (
    "Buka aplikasi Karyawan AI → Settings → Integrations, tekan \"Hubungkan Telegram\", "
    "lalu kirim ke sini: /start KODE"
)
HELP_REPLY = "Untuk menyambungkan pengingat Film Sirah: " + _GET_CODE
ALREADY_REPLY = "Sudah tersambung ✅ Pengingat Film Sirah akan dikirim ke sini."
BAD_CODE_REPLY = "Kode itu tidak berlaku (salah atau sudah lewat 30 menit). Ambil kode baru: " + _GET_CODE


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=utcnow().tzinfo)


class TelegramService:
    def __init__(self, db: Session):
        self.db = db

    def enabled(self) -> bool:
        return bool(settings.telegram_bot_token)

    def _url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}"

    def send(self, chat_id: str, text: str) -> bool:
        if not self.enabled():
            return False
        try:
            response = httpx.post(
                self._url("sendMessage"),
                json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
                timeout=15,
            )
            response.raise_for_status()
            return True
        except Exception as exc:  # never let a chat problem break the caller
            log.warning("Telegram send failed: %s", type(exc).__name__)
            return False

    def start_link(self, user: User) -> dict:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        expires_at = utcnow() + CODE_TTL
        link = self.db.scalar(select(TelegramLink).where(TelegramLink.user_id == user.id))
        if link is None:
            link = TelegramLink(user_id=user.id)
            self.db.add(link)
        link.link_code = code
        link.code_expires_at = expires_at
        self.db.commit()
        username = settings.telegram_bot_username.lstrip("@")
        return {
            "code": code,
            "deep_link": f"https://t.me/{username}?start={code}" if username else None,
            "expires_at": expires_at.isoformat(),
        }

    def poll(self) -> int:
        if not self.enabled():
            return 0
        state = self.db.scalar(select(TelegramState))
        if state is None:
            state = TelegramState(update_offset=0)
            self.db.add(state)
            self.db.flush()
        try:
            response = httpx.get(
                self._url("getUpdates"),
                params={"offset": state.update_offset, "timeout": 0},
                timeout=15,
            )
            response.raise_for_status()
            updates = response.json().get("result") or []
        except Exception as exc:
            log.warning("Telegram getUpdates failed: %s", type(exc).__name__)
            self.db.rollback()
            return 0
        handled = 0
        replies: list[tuple[str, str]] = []
        for update in updates:
            state.update_offset = max(state.update_offset, int(update.get("update_id", 0)) + 1)
            reply = self._handle(update.get("message") or {})
            if reply:
                handled += reply[1] == LINKED_REPLY
                replies.append(reply)
        self.db.commit()
        for chat, text in replies:  # reply only once the link is saved
            self.send(chat, text)
        return handled

    def _handle(self, message: dict) -> tuple[str, str] | None:
        """(chat, reply) for a /start message; other messages get no reply."""
        text = (message.get("text") or "").strip()
        chat_id = (message.get("chat") or {}).get("id")
        parts = text.split()
        if chat_id is None or not parts or parts[0].split("@")[0] != "/start":
            return None
        link = None
        if len(parts) == 2:
            link = self.db.scalar(select(TelegramLink).where(TelegramLink.link_code == parts[1].upper()))
        if link is None or link.code_expires_at is None or _aware(link.code_expires_at) < utcnow():
            linked = self.db.scalar(select(TelegramLink.id).where(TelegramLink.chat_id == str(chat_id)).limit(1))
            if linked:
                return str(chat_id), ALREADY_REPLY
            return str(chat_id), HELP_REPLY if len(parts) != 2 else BAD_CODE_REPLY
        link.chat_id = str(chat_id)
        link.linked_at = utcnow()
        link.link_code = None
        link.code_expires_at = None
        self.db.flush()
        return str(chat_id), LINKED_REPLY

    def chat_ids_for_business(self, business_id: uuid.UUID) -> list[str]:
        owner_id = self.db.scalar(select(Business.owner_id).where(Business.id == business_id))
        if owner_id is None:
            return []
        return [
            c
            for c in self.db.scalars(
                select(TelegramLink.chat_id).where(TelegramLink.user_id == owner_id, TelegramLink.chat_id.is_not(None))
            )
            if c
        ]
