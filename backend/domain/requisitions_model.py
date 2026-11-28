from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, String, Table, UniqueConstraint

from core.db import metadata


brick_requisitions = Table('brick_requisitions', metadata,
    Column('code', String(64), primary_key=True),
    Column('quantity', Integer, nullable=False),
    Column('operator', String(100), nullable=False),
    Column('created_at', DateTime, nullable=False),
    CheckConstraint('quantity > 0'),
)


brick_reservations = Table('brick_reservations', metadata,
    Column('code', String(64), primary_key=True),
    Column('requisition', String(64), ForeignKey('brick_requisitions.code'), nullable=False, index=True),
    Column('rack', String(160), ForeignKey('rack_merges.rack'), nullable=False, index=True),
    Column('quantity', Integer, nullable=False),
    Column('created_at', DateTime, nullable=False),
    UniqueConstraint('requisition', 'rack', name='uq_reservation_requisition_rack'),
    CheckConstraint('quantity > 0'),
)
