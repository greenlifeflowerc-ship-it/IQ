"""Tests for storage.db + storage.audit — logging, reads, CSV export, retention."""
from storage.audit import FAILED, SUCCESS, AuditLog, AuditRecord
from storage.db import Database


def _log(tmp_path):
    db = Database(str(tmp_path / "a.db"))
    return AuditLog(db)


def test_write_and_counts(tmp_path):
    audit = _log(tmp_path)
    audit.record_success(operator_id=1, command_raw="IA 215 IST G 24",
                         type="departure", text_ar="نص", text_en="text")
    audit.record_failure(error="unauthorized", operator_id=999, type="unauthorized")
    counts = audit.counts()
    assert counts == {"total": 2, "success": 1, "failed": 1}


def test_recent_returns_newest_first(tmp_path):
    audit = _log(tmp_path)
    for i in range(3):
        audit.record_success(operator_id=1, command_raw=f"cmd{i}", type="departure")
    rows = audit.recent(limit=2)
    assert len(rows) == 2
    assert rows[0]["command_raw"] == "cmd2"   # newest first


def test_filter_by_status(tmp_path):
    audit = _log(tmp_path)
    audit.record_success(operator_id=1, type="departure")
    audit.record_failure(error="x", operator_id=1, type="departure")
    assert len(audit.recent(status=SUCCESS)) == 1
    assert len(audit.recent(status=FAILED)) == 1


def test_csv_export_roundtrip_arabic(tmp_path):
    audit = _log(tmp_path)
    audit.record_success(operator_id=1, command_raw="IA 215 IST G 24",
                         type="departure", text_ar="مُحَمَّد", text_en="Mohammed",
                         zones="general")
    out = str(tmp_path / "export.csv")
    audit.export_csv(out)
    content = open(out, encoding="utf-8-sig").read()
    assert "id" in content and "text_ar" in content     # header
    assert "مُحَمَّد" in content                          # Arabic preserved
    assert "IA 215 IST G 24" in content


def test_csv_export_to_string(tmp_path):
    audit = _log(tmp_path)
    audit.record_success(operator_id=1, type="paging")
    s = audit.export_csv(None)
    assert s.splitlines()[0].startswith("id,ts_utc")


def test_retention_purges_old_rows(tmp_path):
    audit = _log(tmp_path)
    audit.write(AuditRecord(status=SUCCESS, operator_id=1, type="departure",
                            ts_utc="2000-01-01T00:00:00+00:00"))
    audit.record_success(operator_id=1, type="departure")   # now
    assert audit.counts()["total"] == 2
    removed = audit.purge(retention_days=1)
    assert removed == 1
    assert audit.counts()["total"] == 1


def test_retention_disabled(tmp_path):
    audit = _log(tmp_path)
    audit.record_success(operator_id=1, type="departure")
    assert audit.purge(retention_days=0) == 0    # non-positive disables
