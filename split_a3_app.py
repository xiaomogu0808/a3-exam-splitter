"""Double-click / drag-and-drop front end for split_a3_to_a4.

Uses Win32 native dialogs via ctypes (no tkinter / no extra GUI dependency).

  Drop a PDF onto the exe   -> split sheet 1, show a result dialog.
  Double-click the exe      -> pick a file, choose scope, split.
  Command line (or shortcut) options:
      --all            split every sheet (default: sheet 1 only)
      --panels 2|3|4   force panel count (default: auto detect)
      --rotate auto|ccw|cw|none   auto (default) detects landscape/portrait first
      --margin 8       print margin in mm
"""
import ctypes
import os
import sys
import traceback
from ctypes import wintypes

import split_a3_to_a4 as core

user32 = ctypes.WinDLL("user32", use_last_error=True)
comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)

MB_ICONINFO = 0x40
MB_ICONERROR = 0x10
MB_YESNOCANCEL = 0x03
IDYES, IDNO, IDCANCEL = 6, 7, 2


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


def alert(text, title="A3 试卷拆分", icon=MB_ICONINFO):
    user32.MessageBoxW(None, str(text), title, icon)


def pick_file():
    buf = ctypes.create_unicode_buffer(32768)
    filt = ctypes.create_unicode_buffer("PDF 文件\0*.pdf\0所有文件\0*.*\0")
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.lpstrFilter = ctypes.cast(filt, wintypes.LPCWSTR)
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = "选择要拆分的试卷 PDF"
    ofn.Flags = 0x00080000 | 0x00001000 | 0x00000004 | 0x00000008
    if not comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return None
    return buf.value


def ask_scope():
    return user32.MessageBoxW(
        None,
        "要拆分整本吗？\n\n【是】整本，每张按版面数拆成多页\n"
        "【否】只拆第 1 张\n【取消】退出",
        "拆分范围", MB_YESNOCANCEL | MB_ICONINFO)


def convert(path, do_all, rotation="auto", margin=5.0, panels="auto"):
    logs = []
    try:
        out, n = core.process(path, sheets_spec="1", do_all=do_all,
                              rotation=rotation, margin=margin,
                              panels=panels, log=logs.append)
        alert(f"已生成 {n} 页 A4 纵向 PDF：\n\n{out}\n\n"
              "自动判定版面数，按版心沟槽切分；每版一页，等比缩放居中、5mm 打印边距。",
              "拆分完成")
    except Exception:
        alert(traceback.format_exc()[-1500:], "拆分失败", MB_ICONERROR)


def option(argv, name, default):
    return argv[argv.index(name) + 1] if name in argv and len(argv) > argv.index(name) + 1 else default


def main():
    argv = sys.argv[1:]
    rotation = option(argv, "--rotate", "auto")
    panels = option(argv, "--panels", "auto")
    try:
        margin = float(option(argv, "--margin", "5"))
    except ValueError:
        margin = 5.0

    path = next((a for a in argv if a.lower().endswith(".pdf") and os.path.isfile(a)), None)
    if path:
        convert(os.path.normpath(path), "--all" in argv, rotation, margin, panels)
        return

    p = pick_file()
    if not p:
        alert("已取消。\n\n用法：把 PDF 拖到本程序图标上即可自动拆分；\n"
              "或重新双击本程序，在文件框里选择试卷 PDF。", "A3 试卷拆分")
        return
    r = ask_scope()
    if r == IDCANCEL:
        return
    convert(p, r == IDYES, rotation, margin, panels)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # --windowed has no console: never fail silently, always show why
        alert(traceback.format_exc()[-1800:], "程序出错", MB_ICONERROR)
