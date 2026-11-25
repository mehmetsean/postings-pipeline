from pathlib import Path

NOTICE_NAME = "NOTICE.txt"
NOTICE_TEXT = (
    "All data in this folder is synthetic.\n"
    "All rights reserved. You may view the code and run it to evaluate it. "
    "Commercial use needs a paid license from Mehmet Tuzunkan: "
    "https://www.linkedin.com/in/mstuzunkan\n"
)


def write_notice(folder: Path) -> Path:
    path = folder / NOTICE_NAME
    path.write_text(NOTICE_TEXT, encoding="utf-8", newline="\n")
    return path
