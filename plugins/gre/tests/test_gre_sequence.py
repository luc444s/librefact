from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session, sessionmaker

from plugins.gre.backend.errors import GreConflict
from plugins.gre.backend.models import GreSeries
from plugins.gre.backend.services import documents, series
from plugins.gre.tests.conftest import ReadyClient
from plugins.gre.tests.helpers import despatch_request


def _ready_series(db, tenant_id):
    series.create_series(
        db,
        tenant_id=tenant_id,
        environment_value="BETA",
        document_type="09",
        series="T001",
    )


def test_correlativos_are_unique_and_contiguous(db, certificate):
    _ready_series(db, certificate["tenant_id"])
    numbers = []
    for index in range(3):
        document = documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key=f"synthetic-{index}",
            request=despatch_request(),
            preflight_client=ReadyClient(),
        )
        numbers.append(document.number)

    assert numbers == [1, 2, 3]
    assert db.query(GreSeries).filter_by(series="T001").one().next_number == 4


def test_idempotent_retry_returns_same_document_without_consuming_number(db, certificate):
    _ready_series(db, certificate["tenant_id"])
    first = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="same-key",
        request=despatch_request(),
        preflight_client=ReadyClient(),
    )
    db.commit()
    repeated = documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="same-key",
        request=despatch_request(),
        preflight_client=ReadyClient(),
    )

    assert repeated.id == first.id
    assert repeated.number == first.number == 1
    assert db.query(GreSeries).filter_by(series="T001").one().next_number == 2
    assert len(documents.list_documents(db, tenant_id=certificate["tenant_id"])) == 1


def test_same_idempotency_key_with_different_payload_is_a_conflict(db, certificate):
    _ready_series(db, certificate["tenant_id"])
    documents.create_document(
        db,
        tenant_id=certificate["tenant_id"],
        idempotency_key="same-key",
        request=despatch_request(),
        preflight_client=ReadyClient(),
    )
    changed = despatch_request()
    changed["recipient"] = {
        "doc_type": "6",
        "doc_number": "20111222333",
        "name": "OTRO DESTINATARIO",
    }
    try:
        documents.create_document(
            db,
            tenant_id=certificate["tenant_id"],
            idempotency_key="same-key",
            request=changed,
            preflight_client=ReadyClient(),
        )
        raise AssertionError("Debe rechazar una Idempotency-Key reutilizada con otro payload")
    except GreConflict as error:
        assert error.code == "IDEMPOTENCY_CONFLICT"


def test_postgres_concurrency_produces_unique_contiguous_numbers(db_engine, certificate):
    factory = sessionmaker(bind=db_engine, class_=Session, autoflush=False, expire_on_commit=False)
    with factory() as setup:
        _ready_series(setup, certificate["tenant_id"])
        setup.commit()

    def reserve(index: int) -> int:
        with factory() as session:
            document = documents.create_document(
                session,
                tenant_id=certificate["tenant_id"],
                idempotency_key=f"concurrent-{index}",
                request=despatch_request(),
                preflight_client=ReadyClient(),
            )
            session.commit()
            return document.number

    with ThreadPoolExecutor(max_workers=5) as executor:
        numbers = sorted(executor.map(reserve, range(5)))

    assert numbers == [1, 2, 3, 4, 5]
    with factory() as session:
        assert session.query(GreSeries).filter_by(series="T001").one().next_number == 6
