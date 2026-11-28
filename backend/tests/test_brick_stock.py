"""货架卡留砖接单的规则测试，使用内存 SQLite，不依赖 Redis。"""

import os

os.environ.setdefault('DATABASE_URL', 'sqlite://')
os.environ.setdefault('REDIS_URL', 'redis://localhost:6379/0')
os.environ.setdefault('JWT_SECRET', 'test')

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from core.db import metadata
from domain import brick_stock_service as svc
from domain.brick_stock_schemas import RecordSample, ReserveBricks
from domain.demolitions_model import demolitions
from domain.good_rate import available_count
from domain.brick_stacks_model import brick_stacks
from domain.rack_candidates_model import rack_candidates
from domain.rack_merges_model import rack_merges

USER = {'sub': 'operator@demo.test'}


@pytest.fixture
def conn():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False},
                           poolclass=StaticPool)
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(demolitions.insert().values(
            code='D1', street='西汀', survey='SX', load_grade='饰面', allowed=True))
        connection.execute(brick_stacks.insert().values(
            code='BR-A', origin='D1', length=194.0, perforation=0.17, wet=3,
            weighed=True, pieces=20, merged=True))
        connection.execute(brick_stacks.insert().values(
            code='BR-B', origin='D1', length=210.0, perforation=0.28, wet=4,
            weighed=True, pieces=16, merged=True))
        connection.execute(rack_candidates.insert().values(
            code='C1', member='BR-A', pair='BR-B', cluster_size=2, token='t'))
        connection.execute(rack_merges.insert().values(
            code='P1', candidate='C1', rack='R1', pieces=36, operator_note='样'))
        yield connection


def test_unknown_without_samples(conn):
    rows = svc.availability(conn)
    assert rows[0]['basis'] == 'unknown'
    assert rows[0]['available'] is None
    assert rows[0]['status'] == 'unknown'


def test_sample_gives_conservative_count(conn):
    svc.record_sample(conn, USER, RecordSample(code='S1', rack='R1', good=30, bad=6, full=False))
    row = svc.availability(conn)[0]
    assert row['basis'] == 'sample'
    assert row['available'] is not None and row['available'] <= 30
    assert row['remaining'] == row['available']


def test_full_actual_uses_counts(conn):
    svc.record_sample(conn, USER, RecordSample(code='S1', rack='R1', good=30, bad=6, full=True))
    row = svc.availability(conn)[0]
    assert row['basis'] == 'actual'
    assert row['available'] == 30


def test_reserve_idempotent(conn):
    svc.record_sample(conn, USER, RecordSample(code='S1', rack='R1', good=30, bad=6, full=False))
    first = svc.reserve(conn, USER, ReserveBricks(code='R-1', quantity=20, racks=['R1']))
    second = svc.reserve(conn, USER, ReserveBricks(code='R-1', quantity=20, racks=['R1']))
    assert first['reservations'] == second['reservations']
    assert svc.availability(conn)[0]['reserved'] == 20


def test_shortfall_leaves_nothing(conn):
    svc.record_sample(conn, USER, RecordSample(code='S1', rack='R1', good=30, bad=6, full=False))
    with pytest.raises(Exception):
        svc.reserve(conn, USER, ReserveBricks(code='R-2', quantity=999, racks=['R1']))
    assert svc.reserved_total(conn, 'R1') == 0


def test_downward_sample_honours_reserved(conn):
    svc.record_sample(conn, USER, RecordSample(code='S1', rack='R1', good=30, bad=6, full=False))
    svc.reserve(conn, USER, ReserveBricks(code='R-3', quantity=28, racks=['R1']))
    svc.record_sample(conn, USER, RecordSample(code='S2', rack='R1', good=20, bad=16, full=True))
    row = svc.availability(conn)[0]
    assert row['available'] == 20 and row['reserved'] == 28
    assert row['status'] == 'over'
    assert row['remaining'] == 0


def test_estimate_is_lower_bound(conn):
    count = available_count(36, 30, 6, {'perforation': 0.2, 'wet': 3}, [], full=False)
    assert count is not None and count < 36
