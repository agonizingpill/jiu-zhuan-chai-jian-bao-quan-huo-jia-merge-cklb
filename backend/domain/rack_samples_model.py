from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, String, Table

from core.db import metadata


rack_samples = Table('rack_samples', metadata,
    Column('code', String(64), primary_key=True),
    Column('rack', String(160), ForeignKey('rack_merges.rack'), nullable=False, index=True),
    Column('good', Integer, nullable=False),
    Column('bad', Integer, nullable=False),
    Column('full', Boolean, nullable=False),
    Column('created_at', DateTime, nullable=False),
    CheckConstraint('good >= 0 and bad >= 0 and good + bad > 0'),
)
