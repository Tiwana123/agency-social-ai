from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class BrandStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    paused = "paused"
    incomplete = "incomplete"


class SocialPlatform(str, enum.Enum):
    facebook = "facebook"
    instagram = "instagram"


class AccountConnectionStatus(str, enum.Enum):
    disconnected = "disconnected"
    pending = "pending"
    connected = "connected"
    error = "error"
    expired = "expired"


class KnowledgeType(str, enum.Enum):
    faq = "faq"
    product = "product"
    policy = "policy"
    manual = "manual"
    url = "url"
    document = "document"
    website = "website"
    example = "example"


class KnowledgeApproval(str, enum.Enum):
    approved = "approved"
    unapproved = "unapproved"
    historical = "historical"
    proposed = "proposed"


class KnowledgeSourceKind(str, enum.Enum):
    website = "website"
    instagram = "instagram"
    other = "other"


class KnowledgeSourceStatus(str, enum.Enum):
    active = "active"
    awaiting_meta = "awaiting_meta"
    disabled = "disabled"


class MessageChannel(str, enum.Enum):
    ig_dm = "ig_dm"
    fb_messenger = "fb_messenger"
    ig_comment = "ig_comment"
    fb_comment = "fb_comment"


class MessageDirection(str, enum.Enum):
    inbound = "inbound"
    outbound = "outbound"
    system = "system"


class MessageSender(str, enum.Enum):
    customer = "customer"
    ai = "ai"
    human = "human"
    system = "system"


class EscalationStatus(str, enum.Enum):
    open = "open"
    in_progress = "in_progress"
    resolved = "resolved"
    dismissed = "dismissed"


class ActivityCategory(str, enum.Enum):
    auth = "auth"
    brand = "brand"
    meta = "meta"
    inbox = "inbox"
    automation = "automation"
    knowledge = "knowledge"
    escalation = "escalation"
    settings = "settings"
    system = "system"


# Reuse Postgres enum types safely across tables
_social_platform = Enum(SocialPlatform, name="social_platform")
_message_channel = Enum(MessageChannel, name="message_channel")


class Admin(Base, TimestampMixin):
    __tablename__ = "admins"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), default="Admin")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # TOTP MFA (secret stored Fernet-encrypted; never returned to clients)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mfa_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Session(Base, TimestampMixin):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    admin_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("admins.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    admin: Mapped[Admin] = relationship("Admin")


class Brand(Base, TimestampMixin):
    __tablename__ = "brands"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    status: Mapped[BrandStatus] = mapped_column(
        Enum(BrandStatus, name="brand_status"), default=BrandStatus.draft, nullable=False
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    website_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    setup_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    # Demo brands are fictional sample data — never mixed with real client brands.
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    social_accounts: Mapped[list[SocialAccount]] = relationship(
        "SocialAccount", back_populates="brand", cascade="all, delete-orphan"
    )
    personality: Mapped[Optional[AIPersonality]] = relationship(
        "AIPersonality", back_populates="brand", uselist=False, cascade="all, delete-orphan"
    )
    automation: Mapped[Optional[BrandAutomationSettings]] = relationship(
        "BrandAutomationSettings",
        back_populates="brand",
        uselist=False,
        cascade="all, delete-orphan",
    )


class SocialAccount(Base, TimestampMixin):
    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("brand_id", "platform", "external_id", name="uq_brand_platform_external"),
        # A given Meta Page / IG business account may belong to only one brand
        UniqueConstraint("platform", "external_id", name="uq_platform_external_global"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[SocialPlatform] = mapped_column(_social_platform)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), default="")
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    page_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    ig_business_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    access_token_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[AccountConnectionStatus] = mapped_column(
        Enum(AccountConnectionStatus, name="account_connection_status"),
        default=AccountConnectionStatus.disconnected,
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    brand: Mapped[Brand] = relationship("Brand", back_populates="social_accounts")


class AIPersonality(Base, TimestampMixin):
    __tablename__ = "ai_personalities"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(120), default="Brand Assistant")
    tone: Mapped[str] = mapped_column(String(120), default="friendly professional")
    voice_guidelines: Mapped[str] = mapped_column(Text, default="")
    do_list: Mapped[str] = mapped_column(Text, default="")
    dont_list: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(32), default="en")
    system_prompt_extra: Mapped[str] = mapped_column(Text, default="")
    emoji_policy: Mapped[str] = mapped_column(String(255), default="sparingly")

    brand: Mapped[Brand] = relationship("Brand", back_populates="personality")


class BrandKnowledgeSource(Base, TimestampMixin):
    """Registered external knowledge sources for a brand (website, Instagram, etc.)."""

    __tablename__ = "brand_knowledge_sources"
    __table_args__ = (
        UniqueConstraint("brand_id", "url", name="uq_brand_knowledge_source_url"),
        Index("ix_knowledge_sources_brand", "brand_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[KnowledgeSourceKind] = mapped_column(
        Enum(KnowledgeSourceKind, name="knowledge_source_kind"),
        default=KnowledgeSourceKind.website,
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[KnowledgeSourceStatus] = mapped_column(
        Enum(KnowledgeSourceStatus, name="knowledge_source_status"),
        default=KnowledgeSourceStatus.active,
        nullable=False,
    )
    refresh_daily: Mapped[bool] = mapped_column(Boolean, default=True)
    last_refreshed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    brand: Mapped[Brand] = relationship("Brand", backref="knowledge_sources")


class KnowledgeItem(Base, TimestampMixin):
    __tablename__ = "knowledge_items"
    __table_args__ = (Index("ix_knowledge_brand_approval", "brand_id", "approval_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("brand_knowledge_sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    knowledge_type: Mapped[KnowledgeType] = mapped_column(
        Enum(KnowledgeType, name="knowledge_type"), default=KnowledgeType.manual
    )
    approval_status: Mapped[KnowledgeApproval] = mapped_column(
        Enum(KnowledgeApproval, name="knowledge_approval"), default=KnowledgeApproval.unapproved
    )
    source_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    tags: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    conflict_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    conflict_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refresh_daily: Mapped[bool] = mapped_column(Boolean, default=False)
    last_refreshed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    embeddings: Mapped[list[KnowledgeEmbedding]] = relationship(
        "KnowledgeEmbedding", back_populates="knowledge_item", cascade="all, delete-orphan"
    )
    source: Mapped[Optional[BrandKnowledgeSource]] = relationship("BrandKnowledgeSource")


class KnowledgeEmbedding(Base, TimestampMixin):
    __tablename__ = "knowledge_embeddings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    knowledge_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("knowledge_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Optional[list[float]]] = mapped_column(Vector(384), nullable=True)

    knowledge_item: Mapped[KnowledgeItem] = relationship("KnowledgeItem", back_populates="embeddings")


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint(
            "brand_id", "platform", "external_thread_id", name="uq_brand_platform_thread"
        ),
        Index("ix_conversations_brand_unread", "brand_id", "is_unread"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[SocialPlatform] = mapped_column(_social_platform)
    channel: Mapped[MessageChannel] = mapped_column(_message_channel)
    external_thread_id: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    customer_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    customer_username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_unread: Mapped[bool] = mapped_column(Boolean, default=True)
    is_unanswered: Mapped[bool] = mapped_column(Boolean, default=True)
    human_takeover: Mapped[bool] = mapped_column(Boolean, default=False)
    automation_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    last_message_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_customer_message_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    grouping_deadline: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    messages: Mapped[list[Message]] = relationship(
        "Message", back_populates="conversation", cascade="all, delete-orphan"
    )


class Message(Base, TimestampMixin):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    direction: Mapped[MessageDirection] = mapped_column(
        Enum(MessageDirection, name="message_direction")
    )
    sender: Mapped[MessageSender] = mapped_column(Enum(MessageSender, name="message_sender"))
    channel: Mapped[MessageChannel] = mapped_column(_message_channel)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_hidden_comment: Mapped[bool] = mapped_column(Boolean, default=False)
    classification: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    conversation: Mapped[Conversation] = relationship("Conversation", back_populates="messages")


class CustomerMemory(Base, TimestampMixin):
    __tablename__ = "customer_memories"
    __table_args__ = (
        UniqueConstraint("brand_id", "customer_key", name="uq_brand_customer_memory"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_key: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    facts: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    last_interaction_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Escalation(Base, TimestampMixin):
    __tablename__ = "escalations"
    __table_args__ = (Index("ix_escalations_brand_status", "brand_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[EscalationStatus] = mapped_column(
        Enum(EscalationStatus, name="escalation_status"), default=EscalationStatus.open
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(32), default="normal")
    email_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class BrandAutomationSettings(Base, TimestampMixin):
    __tablename__ = "brand_automation_settings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    automation_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reply_to_dms: Mapped[bool] = mapped_column(Boolean, default=True)
    reply_to_comments: Mapped[bool] = mapped_column(Boolean, default=True)
    moderate_comments: Mapped[bool] = mapped_column(Boolean, default=True)
    keyword_comment_to_dm: Mapped[bool] = mapped_column(Boolean, default=False)
    comment_keywords: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    spam_keywords: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    holding_message: Mapped[str] = mapped_column(
        Text,
        default="Thanks for your message — a team member will follow up shortly.",
    )
    grouping_window_seconds: Mapped[int] = mapped_column(Integer, default=45)

    brand: Mapped[Brand] = relationship("Brand", back_populates="automation")


class GlobalSettings(Base, TimestampMixin):
    __tablename__ = "global_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    global_automation_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    emergency_shutdown: Mapped[bool] = mapped_column(Boolean, default=False)
    emergency_shutdown_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    emergency_shutdown_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    extras: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class ActivityLog(Base, TimestampMixin):
    __tablename__ = "activity_logs"
    __table_args__ = (Index("ix_activity_brand_created", "brand_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="SET NULL"), nullable=True, index=True
    )
    admin_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("admins.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[ActivityCategory] = mapped_column(
        Enum(ActivityCategory, name="activity_category"), default=ActivityCategory.system
    )
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class OAuthState(Base, TimestampMixin):
    __tablename__ = "oauth_states"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    state: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class MetaPendingSelection(Base, TimestampMixin):
    """Temporary store of pages/IG accounts after OAuth before user picks which to link."""

    __tablename__ = "meta_pending_selections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    pages_json: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
