from fastapi import APIRouter, Depends

from core.auth import actor, allow
from core.audit import record
from core.db import transaction
from domain import brick_stock_service as service
from domain.brick_stock_schemas import RecordSample, ReserveBricks

router = APIRouter()


@router.get('/brick_stock/availability')
def list_availability(user=Depends(actor)):
    with transaction() as conn:
        return service.availability(conn)


@router.get('/brick_stock/samples')
def list_samples(user=Depends(actor)):
    with transaction() as conn:
        return service.scan_samples(conn)


@router.get('/brick_stock/requisitions')
def list_requisitions(user=Depends(actor)):
    with transaction() as conn:
        return [service.requirement(record, service.reservation_lines(conn, record['code']))
                for record in service.scan_requisitions(conn)]


@router.post('/brick_stock/record-sample')
def record_sample(data: RecordSample, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.record_sample(conn, user, data)
        record(conn, user, 'brick_stock.record_sample')
        return output


@router.post('/brick_stock/reserve')
def reserve(data: ReserveBricks, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.reserve(conn, user, data)
        record(conn, user, 'brick_stock.reserve')
        return output
