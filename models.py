from __future__ import annotations
from sqlalchemy import Column, Integer, String, Table, ForeignKey, Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
import enum

from database import Base


pin_tags = Table(
    "pin_tags",
    Base.metadata,
    Column("pin_id", ForeignKey("pins.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Role(enum.Enum):
    user = "user"
    admin = "admin"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(SAEnum(Role), default=Role.user)

    pins: Mapped[list["Pin"]] = relationship(back_populates="owner")


class Pin(Base):
    __tablename__ = "pins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(10000), default="")
    image_url: Mapped[str] = mapped_column(String(500), nullable=False)

    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    owner: Mapped[User | None] = relationship(back_populates="pins")

    tags: Mapped[list["Tag"]] = relationship("Tag", secondary=pin_tags, back_populates="pins")


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)

    pins: Mapped[list["Pin"]] = relationship("Pin", secondary=pin_tags, back_populates="tags")
