"""
Shared SQLAlchemy declarative base.
Imported by both models.py and usage.py to avoid circular imports.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
