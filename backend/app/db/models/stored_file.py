from datetime import datetime

from sqlalchemy import Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime


class StoredFile(Base):
    """A copy of an uploaded file (photo, QR image) kept in the database.

    Free hosts such as Render wipe their disk on every restart; with this copy
    a file whose disk version vanished is restored the next time it is opened.
    """

    __tablename__ = "stored_files"

    storage_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, server_default=func.now())
