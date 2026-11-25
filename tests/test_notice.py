from pathlib import Path

from postings_pipeline.notice import NOTICE_TEXT, write_notice


def test_writes_notice_file(tmp_path: Path) -> None:
    path = write_notice(tmp_path)
    assert path == tmp_path / "NOTICE.txt"
    text = path.read_text(encoding="utf-8")
    assert text == NOTICE_TEXT
    assert text.startswith("All data in this folder is synthetic.")
    assert "All rights reserved." in text
    assert text.endswith("\n")
    assert "\r" not in text
