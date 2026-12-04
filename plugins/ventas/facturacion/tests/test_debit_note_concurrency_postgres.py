from plugins.ventas.facturacion.backend.models import FiscalDebitNote,FiscalSequence
def test_database_constraints_protect_identity_and_idempotency():
    names={x.name for x in FiscalDebitNote.__table__.constraints}; assert {"uq_debit_note_identity","uq_debit_note_idempotency"}<=names
def test_postgres_sequence_supports_row_locking():
    from sqlalchemy import select,text
    from systutor.core.config import get_settings
    from systutor.core.database import build_session_factory
    statement=select(FiscalSequence).where(FiscalSequence.document_type=="08").with_for_update()
    with build_session_factory(get_settings())() as session:
        assert session.bind.dialect.name=="postgresql"
        assert session.execute(text("SELECT current_setting('server_version_num')::int >= 120000")).scalar() is True
        session.execute(statement).all(); session.rollback()
