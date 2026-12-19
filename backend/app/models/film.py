from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin, utcnow


def _fk(table: str, *, nullable: bool = False, index: bool = True):
    return mapped_column(
        Uuid(as_uuid=True), ForeignKey(f"{table}.id", ondelete="CASCADE"), nullable=nullable, index=index
    )


class FilmSeries(UUIDPrimaryKeyMixin, Base):
    """A faceless 3D animated film series (the Sirah), whose clips the owner makes in Google Flow."""

    __tablename__ = "film_series"

    business_id: Mapped[uuid.UUID] = _fk("businesses")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    style: Mapped[str] = mapped_column(String(400), default="")
    # Free text shown to the writer.
    rules_note: Mapped[str] = mapped_column(Text, default="")
    # Names the owner adds to the on-screen ban.
    extra_forbidden: Mapped[list] = mapped_column(JSON, default=list)
    # none | drafting | draft_failed | needs_approval | approved
    plan_status: Mapped[str] = mapped_column(String(20), default="none")
    plan_error: Mapped[str] = mapped_column(String(1000), default="")
    # The fact checker reviews each script and approves it when it passes (owner approval otherwise).
    auto_approve: Mapped[bool] = mapped_column(Boolean, default=True)
    # When plan drafting last started (a stuck "drafting" may be rewritten after a while).
    draft_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FilmPlanItem(UUIDPrimaryKeyMixin, Base):
    """One planned episode of the series, in story order."""

    __tablename__ = "film_plan_items"
    __table_args__ = (UniqueConstraint("series_id", "position", name="uq_film_plan_series_position"),)

    series_id: Mapped[uuid.UUID] = _fk("film_series")
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-based
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    era: Mapped[str] = mapped_column(String(120), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    key_events: Mapped[list] = mapped_column(JSON, default=list)
    source_book: Mapped[str] = mapped_column(String(300), default="")
    episode_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FilmCharacter(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "film_characters"
    __table_args__ = (UniqueConstraint("series_id", "key", name="uq_film_character_series_key"),)

    series_id: Mapped[uuid.UUID] = _fk("film_series")
    key: Mapped[str] = mapped_column(String(40), nullable=False)  # UPPER_SNAKE
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # frame | companion | ordinary
    kind: Mapped[str] = mapped_column(String(20), default="ordinary")
    # English, fixed, copied verbatim into prompts (without the faceless phrase).
    description: Mapped[str] = mapped_column(Text, default="")
    sheet_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FilmEpisode(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "film_episodes"
    __table_args__ = (UniqueConstraint("plan_item_id", name="uq_film_episode_plan_item"),)

    series_id: Mapped[uuid.UUID] = _fk("film_series")
    business_id: Mapped[uuid.UUID] = _fk("businesses")
    # One ContentProject per episode (content_type="film_episode").
    project_id: Mapped[uuid.UUID] = _fk("content_projects")
    plan_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("film_plan_items.id", ondelete="SET NULL"), nullable=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(300), default="")
    lesson: Mapped[str] = mapped_column(String(500), default="")
    target_seconds: Mapped[int] = mapped_column(Integer, default=300)
    # drafting | draft_failed | needs_approval | approved | clips_complete
    status: Mapped[str] = mapped_column(String(30), default="drafting")
    error: Mapped[str] = mapped_column(String(1000), default="")
    draft_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Assembled video and YouTube upload: none | assembling | uploading | retrying | published | failed
    video_status: Mapped[str] = mapped_column(String(20), default="none")
    video_error: Mapped[str] = mapped_column(String(1000), default="")
    video_url: Mapped[str] = mapped_column(String(500), default="")
    youtube_video_id: Mapped[str] = mapped_column(String(40), default="")
    youtube_privacy: Mapped[str] = mapped_column(String(20), default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Verified texts the script may cite (R1, R2, ...); None: written without the hadith library.
    refs: Mapped[list | None] = mapped_column(JSON, nullable=True)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FilmShot(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "film_shots"
    __table_args__ = (UniqueConstraint("episode_id", "number", name="uq_film_shot_episode_number"),)

    episode_id: Mapped[uuid.UUID] = _fk("film_episodes")
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-based
    start_seconds: Mapped[int] = mapped_column(Integer, default=0)
    part_title: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str] = mapped_column(String(500), default="")
    characters: Mapped[list] = mapped_column(JSON, default=list)  # character keys
    start_frame: Mapped[str] = mapped_column(Text, default="")
    camera: Mapped[str] = mapped_column(String(500), default="")
    actions: Mapped[list] = mapped_column(JSON, default=list)  # [{"from", "to", "text"}]
    dialogue: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {"speaker", "tone", "line"}
    narration: Mapped[str] = mapped_column(Text, default="")
    ambience: Mapped[str] = mapped_column(String(500), default="")
    source_ref: Mapped[str] = mapped_column(String(300), default="")
    # needs_approval | approved | rewrite_requested
    approval: Mapped[str] = mapped_column(String(20), default="needs_approval")
    owner_note: Mapped[str] = mapped_column(String(1000), default="")
    frame_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    clip_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FilmQuota(UUIDPrimaryKeyMixin, Base):
    """Which shots the owner has taken on a given day (WIB), against the daily Flow clip limit."""

    __tablename__ = "film_quotas"
    __table_args__ = (UniqueConstraint("business_id", "day", name="uq_film_quota_business_day"),)

    business_id: Mapped[uuid.UUID] = _fk("businesses")
    day: Mapped[date] = mapped_column(Date, nullable=False)
    shot_ids: Mapped[list] = mapped_column(JSON, default=list)


class HadithText(Base):
    """One hadith (Arabic + Indonesian) or one Qur'an verse from the open hadith/Qur'an library."""

    __tablename__ = "hadith_texts"
    __table_args__ = (UniqueConstraint("collection", "number", name="uq_hadith_collection_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # bukhari | muslim | abudawud | tirmidhi | nasai | ibnmajah | quran
    collection: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    # The library's hadith number, or "surah:verse" for the Qur'an.
    number: Mapped[str] = mapped_column(String(20), nullable=False)
    book: Mapped[str] = mapped_column(String(300), default="")
    arabic: Mapped[str] = mapped_column(Text, default="")
    # Arabic without vowel marks and with letters normalized, for phrase search.
    arabic_plain: Mapped[str] = mapped_column(Text, default="")
    indonesian: Mapped[str] = mapped_column(Text, default="")
    # Al-Albani's grade (Sunan only); empty for Bukhari, Muslim and the Qur'an.
    grade: Mapped[str] = mapped_column(String(100), default="")


class TelegramLink(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "telegram_links"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    chat_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    link_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TelegramState(UUIDPrimaryKeyMixin, Base):
    """Single row: how far the bot has read Telegram updates."""

    __tablename__ = "telegram_state"

    update_offset: Mapped[int] = mapped_column(Integer, default=0)
