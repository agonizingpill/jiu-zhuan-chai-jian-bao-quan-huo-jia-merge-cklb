"""货架可留砖数与接单额度。

每个货架的可用好砖数按优先级得出：

1. 整架实点：点过的架直接用实点里的好砖数。
2. 抽检：按本架抽检比例，用其他货架的孔形/湿度拟合好砖率先验，取九成
   预测下限，折成可留好砖数。
3. 两者都没有：算不出，available 为 None，须等整架实点。

已留砖数按接单入账，不因补抽检下调而回退；超留的货架停止接单。
"""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select

from core.records import need
from domain.brick_stacks_model import brick_stacks
from domain.good_rate import available_count
from domain.rack_candidates_model import rack_candidates
from domain.rack_merges_model import rack_merges
from domain.rack_samples_model import rack_samples
from domain.requisitions_model import brick_requisitions, brick_reservations

BASIS_ACTUAL = 'actual'
BASIS_SAMPLE = 'sample'
BASIS_UNKNOWN = 'unknown'

STATUS_READY = 'ready'
STATUS_FULL = 'full'
STATUS_OVER = 'over'
STATUS_UNKNOWN = 'unknown'


def get_rack(conn, rack, lock=False):
    query = select(rack_merges).where(rack_merges.c.rack == rack)
    if lock:
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    if row is None:
        raise HTTPException(404, detail=f'找不到货架 {rack}')
    return dict(row)


def get_requisition(conn, code, lock=False):
    query = select(brick_requisitions).where(brick_requisitions.c.code == code)
    if lock:
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    return dict(row) if row is not None else None


def scan_requisitions(conn):
    return [dict(row) for row in conn.execute(
        select(brick_requisitions).order_by(brick_requisitions.c.code)).mappings()]


def scan_samples(conn):
    return [dict(row) for row in conn.execute(
        select(rack_samples).order_by(rack_samples.c.code)).mappings()]


def reservation_lines(conn, requisition):
    return [dict(row) for row in conn.execute(
        select(brick_reservations).where(brick_reservations.c.requisition == requisition)
        .order_by(brick_reservations.c.code)).mappings()]


def sample_rows(conn, rack):
    return [dict(row) for row in conn.execute(
        select(rack_samples).where(rack_samples.c.rack == rack)).mappings()]


def reserved_total(conn, rack):
    value = conn.scalar(select(func.coalesce(func.sum(brick_reservations.c.quantity), 0))
                        .where(brick_reservations.c.rack == rack))
    return int(value or 0)


def rack_feature(conn, card):
    """按两垛砖数加权求原垛孔隙比与含湿率；找不到原垛时返回 None。"""
    candidate = conn.execute(select(rack_candidates)
                              .where(rack_candidates.c.code == card['candidate'])).mappings().first()
    if candidate is None:
        return None
    weight = 0
    perforation = 0.0
    wet = 0.0
    for key in (candidate['member'], candidate['pair']):
        stack = conn.execute(select(brick_stacks).where(brick_stacks.c.code == key)).mappings().first()
        if stack is None:
            return None
        weight += stack['pieces']
        perforation += stack['perforation'] * stack['pieces']
        wet += stack['wet'] * stack['pieces']
    if weight <= 0:
        return None
    return {'perforation': perforation / weight, 'wet': wet / weight}


def _numbers(samples):
    """整架实点优先；没有实点时合并补抽检读数。"""
    fulls = [row for row in samples if row['full']]
    if fulls:
        full = max(fulls, key=lambda row: row['created_at'])
        return BASIS_ACTUAL, full['good'], full['bad'], True
    good = sum(row['good'] for row in samples)
    bad = sum(row['bad'] for row in samples)
    if good + bad <= 0:
        return BASIS_UNKNOWN, 0, 0, False
    return BASIS_SAMPLE, good, bad, False


def _snapshot(conn):
    cards = [dict(row) for row in conn.execute(
        select(rack_merges).order_by(rack_merges.c.rack)).mappings()]
    observed = []
    for card in cards:
        basis, good, bad, full = _numbers(sample_rows(conn, card['rack']))
        observed.append({
            'card': card,
            'feature': rack_feature(conn, card),
            'basis': basis,
            'full': full,
            'good': good,
            'bad': bad,
            'reserved': reserved_total(conn, card['rack']),
        })

    peers = [{'rack': item['card']['rack'], 'good': item['good'],
              'bad': item['bad'], **item['feature']}
             for item in observed
             if item['good'] + item['bad'] > 0 and item['feature'] is not None]

    rows = []
    for item in observed:
        card = item['card']
        pieces = max(0, int(card['pieces']))
        if item['basis'] == BASIS_UNKNOWN or item['good'] + item['bad'] <= 0:
            basis = BASIS_UNKNOWN
            available = None
        else:
            own = [peer for peer in peers if peer['rack'] != card['rack']]
            available = available_count(pieces, item['good'], item['bad'],
                                        item['feature'], own, full=item['full'])
            basis = item['basis']
        reserved = item['reserved']
        if available is None:
            remaining = 0
            status = STATUS_UNKNOWN
        else:
            remaining = max(0, available - reserved)
            if reserved > available:
                status = STATUS_OVER
            elif remaining == 0:
                status = STATUS_FULL
            else:
                status = STATUS_READY
        rows.append({
            'rack': card['rack'],
            'pieces': pieces,
            'basis': basis,
            'sampled': item['good'] + item['bad'],
            'good': item['good'],
            'bad': item['bad'],
            'available': available,
            'reserved': reserved,
            'remaining': remaining,
            'status': status,
        })
    return rows


def availability(conn):
    return _snapshot(conn)


def availability_by_rack(conn, racks):
    rows = {row['rack']: row for row in _snapshot(conn)}
    return [rows[rack] for rack in dict.fromkeys(racks) if rack in rows]


def plan_reservations(rows, quantity):
    """按所选货架顺序用可接单余量装下整张领料单；凑不齐返回 None。"""
    if quantity <= 0:
        return None
    plan = []
    left = quantity
    for row in rows:
        take = min(left, row['remaining'])
        if take > 0:
            plan.append({'rack': row['rack'], 'quantity': take})
            left -= take
        if left <= 0:
            break
    return plan if left <= 0 else None


def record_sample(conn, user, data):
    card = get_rack(conn, data.rack, lock=True)
    need(data.good >= 0 and data.bad >= 0 and data.good + data.bad > 0, '抽检好坏砖数不合法')
    pulled = sum(row['good'] + row['bad'] for row in sample_rows(conn, data.rack))
    if data.full:
        need(data.good + data.bad == card['pieces'], '整架实点好坏砖数须合计整架砖数')
    else:
        need(pulled + data.good + data.bad <= card['pieces'], '累计抽检砖数超过货架合计砖数，请直接整架实点')
    row = {'code': data.code, 'rack': data.rack, 'good': data.good, 'bad': data.bad,
           'full': data.full, 'created_at': datetime.now(timezone.utc)}
    conn.execute(rack_samples.insert().values(**row))
    return row


def reserve(conn, user, data):
    """接领料单：按接单入账时的额度跨架留砖。

    同一领料单号重试直接返回已入账的留砖，不重复占数。
    """
    need(data.quantity > 0, '领料数须为正')
    racks = list(dict.fromkeys(r.strip() for r in data.racks if r.strip()))
    need(bool(racks), '请选择留砖货架')
    for key in sorted(racks):
        get_rack(conn, key, lock=True)

    existing = get_requisition(conn, data.code, lock=True)
    if existing is not None:
        return requirement(existing, reservation_lines(conn, data.code))

    rows = availability_by_rack(conn, racks)
    need(len(rows) == len(racks), '所选货架不存在')
    need(any(row['status'] != STATUS_UNKNOWN for row in rows),
         '所选货架均无抽检或整架实点，须先抽检或等整架实点')
    plan = plan_reservations(rows, data.quantity)
    need(plan is not None, '跨架可留砖数不足以凑齐领料单，整单不留')

    now = datetime.now(timezone.utc)
    record = {'code': data.code, 'quantity': data.quantity,
              'operator': user['sub'], 'created_at': now}
    conn.execute(brick_requisitions.insert().values(**record))
    for index, line in enumerate(plan, start=1):
        conn.execute(brick_reservations.insert().values(
            code=f'{data.code}-{index}', requisition=data.code, rack=line['rack'],
            quantity=line['quantity'], created_at=now))
    return requirement(record, plan)


def requirement(record, lines):
    return {
        'code': record['code'],
        'quantity': record['quantity'],
        'operator': record.get('operator'),
        'created_at': record.get('created_at'),
        'reservations': [{'rack': line['rack'], 'quantity': line['quantity']} for line in lines],
    }
