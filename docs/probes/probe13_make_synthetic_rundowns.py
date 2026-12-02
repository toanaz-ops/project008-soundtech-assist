"""Generate tests/data/synthetic-rundown-a.xlsx and synthetic-rundown-b.xlsx.

Both workbooks are INVENTED: every title, name and phrase below is made up.
They keep only the structural shape the ingest tests rely on:

  a  sheets 'LIST' (hidden junk) + 'Rundown'; headers on row 4; column A empty;
     id/time/title in B/C/F; performers header 'On stage'; 9 performer fragments.
  b  one sheet 'KB 8.1'; headers on row 5 starting in column A ('TT', 'Thời gian...');
     id/time/title in A/B/E; performers header 'Thực hiện'; 31 performer fragments
     (19 resolve, 8 are ignored, 4 stay unread against the shipped vocabulary).

    python docs/probes/probe13_make_synthetic_rundowns.py
"""

from pathlib import Path

from openpyxl import Workbook

DATA = Path(__file__).resolve().parents[2] / "tests" / "data"

# --- a: 16 data rows (5..20) ------------------------------------------------
A_ROWS = [
    # id, start, end, duration, description, on stage, sound, lighting, led, prep, pic
    ("1", "18:00", "18:15", "0:15", "Welcome drinks", "", "Ambient music", "Warm wash", "Logo loop", "", "Alex"),
    ("2", "18:15", "18:20", "0:05", "Opening", "MC", "2 handheld mics", "Spot on MC", "Title card", "Test mics", "Blake"),
    ("3", "18:20", "18:30", "0:10", "Welcome speech", "Phát biểu", "Lectern mic", "Spot", "Slides", "", "Casey"),
    ("4", "18:30", "18:50", "0:20", "Acoustic set", "Ca sĩ, Piano", "Vocal + keys", "Stage blue", "Visuals", "Line check", "Drew"),
    ("5", "18:50", "19:00", "0:10", "Guest greeting", "Khách mời", "Handheld mic", "Spot", "", "", "Emery"),
    ("6", "19:00", "19:20", "0:20", "Dinner", "", "Background music", "Dim", "Loop", "", "Alex"),
    ("7", "19:20", "19:35", "0:15", "Awards", "Trao giải", "Fanfare cue", "Gold wash", "Names", "Trophies", "Blake"),
    ("8", "19:35", "19:50", "0:15", "Raffle", "Quay số, MC", "Drum roll cue", "Chase", "Numbers", "", "Casey"),
    ("9", "19:50", "20:00", "0:10", "Closing", "Band nhạc", "Full band", "Full stage", "Thanks", "", "Drew"),
    ("10", "20:00", "20:10", "0:10", "", "", "", "", "", "", ""),
    ("11", "20:10", "20:20", "0:10", "Photo call", "", "", "House lights", "", "", "Emery"),
    ("12", "20:20", "20:30", "0:10", "Networking", "", "Ambient music", "Warm wash", "Loop", "", "Alex"),
    ("13", "20:30", "20:40", "0:10", "Cleanup", "", "", "House lights", "", "", "Blake"),
    ("14", "20:40", "20:50", "0:10", "Load out A", "", "", "", "", "", "Casey"),
    ("15", "20:50", "21:00", "0:10", "Load out B", "", "", "", "", "", "Drew"),
    ("16", "21:00", "21:10", "0:10", "End of event", "", "", "", "", "", "Emery"),
]

# --- b: 23 data rows (6..28); some are merged section rows -----------------
B_SECTIONS = {6: "PHẦN 1 - MỞ ĐẦU", 8: "PHẦN 2 - GIAO LƯU", 9: "Nghỉ giải lao", 13: "PHẦN 3 - TRAO GIẢI"}
B_ROWS = {
    7: ("1", "17:00", "0:10", "17:10", "Đón khách", "MC, Hoa tươi", "Logo", "Đèn chào", "Nhạc nền", ""),
    10: ("2", "17:30", "0:10", "17:40", "Khai mạc", "Dẫn chương trình; Phát biểu", "Slide", "Đèn spot", "Mic bàn", ""),
    11: ("3", "17:40", "0:15", "17:55", "Văn nghệ 1", "Ca sĩ\nKeyboard", "Visual", "Đèn màu", "Mic + keys", ""),
    12: ("4", "17:55", "0:10", "18:05", "Giao lưu", "Khách mời, Đội", "", "Đèn spot", "Mic cầm tay", ""),
    14: ("5", "18:05", "0:10", "18:15", "Trao giải 1", "Trao giải / Huy chương", "Danh sách", "Đèn vàng", "Nhạc nhấn", ""),
    15: ("6", "18:15", "0:10", "18:25", "Trao giải 2", "Vinh danh, Hoa tươi", "Danh sách", "Đèn vàng", "Nhạc nhấn", ""),
    16: ("7", "18:25", "0:15", "18:40", "Văn nghệ 2", "Band nhạc, Vocal, Bass", "Visual", "Đèn màu", "Full band", ""),
    17: ("8", "18:40", "0:10", "18:50", "Quay số", "Quay số; Loto", "Số", "Chase", "Nhạc nhấn", ""),
    18: ("9", "18:50", "0:10", "19:00", "Chụp hình", "Chụp hình, Quay phim", "", "Sáng đều", "", ""),
    19: ("10", "19:00", "0:10", "19:10", "Tặng quà", "Tặng kỉ niệm chương, nhóm", "", "Đèn spot", "", ""),
    20: ("11", "19:10", "0:10", "19:20", "Phát biểu", "Giám đốc; Ban lãnh đạo", "Slide", "Đèn spot", "Mic bàn", ""),
    21: ("12", "19:20", "0:10", "19:30", "Văn nghệ 3", "Piano, Nhạc nhẹ", "Visual", "Đèn xanh", "Piano", ""),
    22: ("13", "19:30", "0:10", "19:40", "Check in", "Check in; Phòng ban", "", "", "", ""),
    23: ("14", "19:40", "0:10", "19:50", "Lên sân khấu", "Đại diện; mời lên SK", "", "Đèn spot", "Mic", ""),
    24: ("15", "19:50", "0:10", "20:00", "Tiết mục cuối", "Tiết mục, Câu lạc bộ Mẫu Xanh", "Visual", "Đèn màu", "", ""),
    25: ("16", "20:00", "0:10", "20:10", "Cảm ơn", "", "Cảm ơn", "Đèn sáng", "", ""),
    26: ("17", "20:10", "0:10", "20:20", "Bế mạc", "", "", "", "", ""),
    27: ("18", "20:20", "0:10", "20:30", "Dọn dẹp", "", "", "", "", ""),
    28: ("19", "20:30", "0:10", "20:40", "Hết chương trình", "", "", "", "", ""),
}


def make_a() -> None:
    book = Workbook()
    junk = book.active
    junk.title = "LIST"
    for number, value in enumerate(["Option one", "Option two", "Option three"], start=1):
        junk[f"A{number}"] = value
    junk.sheet_state = "hidden"

    sheet = book.create_sheet("Rundown")
    sheet["B2"] = "SYNTHETIC EVENT RUNDOWN (invented)"
    sheet["B3"] = "Time & Location: Example Hall, Nowhere City"
    sheet.merge_cells("B2:L2")
    sheet.merge_cells("B3:L3")
    heads = ["No.", "Start", "End", "Duration", "Description", "On stage", "Sound",
             "Lighting", "LED screen", "CHUẨN BỊ", "PIC"]
    for column, heading in zip("BCDEFGHIJKL", heads):
        sheet[f"{column}4"] = heading
    for offset, row in enumerate(A_ROWS, start=5):
        for column, value in zip("BCDEFGHIJKL", row):
            if value:
                sheet[f"{column}{offset}"] = value
    book.save(DATA / "synthetic-rundown-a.xlsx")


def make_b() -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "KB 8.1"
    sheet["A1"] = "SYNTHETIC YEAR-END SCRIPT (invented)"
    sheet["A2"] = "EXAMPLE ORGANISATION"
    sheet.merge_cells("A1:J1")
    sheet.merge_cells("A2:J2")
    sheet["D3"] = "Thời gian:"
    sheet["E3"] = "17h00 - 21h00"
    sheet["D4"] = "Địa điểm:"
    sheet["E4"] = "Example Hall, Nowhere City"
    heads = ["TT", "Thời gian\nbắt đầu", "Thời lượng\n(giờ/phút)", "Thời gian\nkết thúc",
             "Nội dung", "Thực hiện", "Khách A", "Đối tác", "Led", "Âm thanh"]
    for column, heading in zip("ABCDEFGHIJ", heads):
        sheet[f"{column}5"] = heading
    for number, text in B_SECTIONS.items():
        sheet[f"A{number}"] = text
        sheet.merge_cells(f"A{number}:J{number}")
    for number, row in B_ROWS.items():
        # row = id, start, length, end, title, performers, a(led), b(light), sound, spare
        ident, start, length, end, title, performers, led, light, sound, _ = row
        for column, value in zip("ABCDEFGIJ", (ident, start, length, end, title, performers,
                                               light, led, sound)):
            if value:
                sheet[f"{column}{number}"] = value
    book.save(DATA / "synthetic-rundown-b.xlsx")


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    make_a()
    make_b()
    print(f"wrote synthetic-rundown-a.xlsx and synthetic-rundown-b.xlsx under {DATA}")
