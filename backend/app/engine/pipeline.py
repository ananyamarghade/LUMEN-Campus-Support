from typing import Any

from sqlalchemy.orm import Session

from backend.app.engine.detector import detect_and_update_findings
from backend.app.engine.recommendations import sync_actions_for_student
from backend.app.engine.signals import rebuild_student_signals


def recompute_student_pipeline(db: Session, student_id: str) -> dict[str, Any]:
    series_map = rebuild_student_signals(db, student_id)
    findings, pass_mark_notes, open_question = detect_and_update_findings(db, student_id, series_map)
    rec_meta = sync_actions_for_student(db, student_id, findings[0], pass_mark_notes, series_map)
    db.commit()
    return {
        "student_id": student_id,
        "finding": findings[0],
        "pass_mark_notes": pass_mark_notes,
        "open_question": open_question,
        "recommendations_meta": rec_meta,
    }
