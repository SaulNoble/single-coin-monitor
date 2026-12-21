"""Sleek always-on-top WLD price widget with drag-move & drag-to-resize."""
from __future__ import annotations

import ctypes
import json
import os
import tkinter as tk
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATUS_PATH = ROOT / "state" / "status.json"
WIDGET_PID_PATH = ROOT / "state" / "widget.pid"
WIDGET_POS_PATH = ROOT / "state" / "widget_pos.json"

BG = "#0b1220"
BORDER = "#38bdf8"
ALERT_BORDER = "#22c55e"
FG_MAIN = "#f8fafc"
FG_MUTED = "#93c5fd"
FG_SUB = "#64748b"
COLOR_UP = "#4ade80"
COLOR_DOWN = "#f87171"
BG_UP = "#14532d"
BG_DOWN = "#7f1d1d"
COLOR_WARN = "#fbbf24"

SRC_LABELS = {
    "binance_futures": "BN永续",
    "binance_spot": "BN现货",
    "okx_swap": "OKX",
    "bybit_linear": "BYBIT",
}


def get_work_area() -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, 1920, 1040


class WldPriceWidget:
    def __init__(self) -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.95)
        self.root.configure(bg=BORDER)

        self.locked = tk.BooleanVar(value=False)
        self.scale = 1.8
        self._drag_origin: tuple[int, int] | None = None
        self._resize_origin: tuple[int, int, float, int] | None = None

        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(fill="both", expand=True, padx=2, pady=2)

        self.top_row = tk.Frame(self.frame, bg=BG)
        self.top_row.pack(fill="x")

        self.lbl_dot = tk.Label(self.top_row, text="●", fg=COLOR_UP, bg=BG)
        self.lbl_dot.pack(side="left")

        self.lbl_sym = tk.Label(self.top_row, text="WLD", fg=FG_MAIN, bg=BG)
        self.lbl_sym.pack(side="left")

        self.lbl_src = tk.Label(self.top_row, text="BN永续", fg=FG_SUB, bg=BG)
        self.lbl_src.pack(side="left")

        self.lbl_chg = tk.Label(self.top_row, text="5m --", fg=FG_MAIN, bg="#1e293b")
        self.lbl_chg.pack(side="right")

        self.mid_row = tk.Frame(self.frame, bg=BG)
        self.mid_row.pack(fill="x")

        self.lbl_price = tk.Label(self.mid_row, text="$--.----", fg=FG_MAIN, bg=BG, anchor="w")
        self.lbl_price.pack(side="left", fill="x", expand=True)

        self.grip = tk.Label(self.mid_row, text="◢", fg=FG_SUB, bg=BG, cursor="size_nw_se")
        self.grip.pack(side="right", anchor="se")

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_checkbutton(label="锁定当前位置", variable=self.locked)
        self.menu.add_command(label="复位到右下角", command=self.snap_bottom_right)
        self.menu.add_command(label="恢复默认大小", command=self._reset_scale)

        self.root.protocol("WM_DELETE_WINDOW", lambda: None)
        for seq in ("<Alt-F4>", "<Escape>", "<Control-w>", "<Control-W>", "<Control-q>", "<Control-Q>"):
            self.root.bind_all(seq, lambda _e: "break")

        drag_widgets = (
            self.root, self.frame, self.top_row, self.mid_row,
            self.lbl_dot, self.lbl_sym, self.lbl_src, self.lbl_chg, self.lbl_price,
        )
        for w in drag_widgets:
            w.bind("<Button-3>", self._show_menu)
            w.bind("<ButtonPress-1>", self._on_press)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", self._on_release)
            w.bind("<Control-MouseWheel>", self._on_wheel)

        self.grip.bind("<Button-3>", self._show_menu)
        self.grip.bind("<ButtonPress-1>", self._on_resize_press)
        self.grip.bind("<B1-Motion>", self._on_resize_drag)
        self.grip.bind("<ButtonRelease-1>", self._on_resize_release)

        restored = self._restore_state()
        self._apply_scale(self.scale)
        if not restored:
            self.snap_bottom_right()
        self._poll()

    def _apply_scale(self, scale: float) -> None:
        self.scale = max(0.5, min(4.0, round(scale, 2)))
        s = self.scale
        px, py = max(8, int(14 * s)), max(5, int(9 * s))
        self.frame.configure(padx=px, pady=py)
        self.lbl_dot.configure(font=("Segoe UI", max(7, int(10 * s)), "bold"))
        self.lbl_sym.configure(font=("Segoe UI", max(8, int(11 * s)), "bold"), padx=max(2, int(4 * s)))
        self.lbl_src.configure(font=("Microsoft YaHei UI", max(7, int(9 * s))), padx=max(2, int(4 * s)))
        self.lbl_chg.configure(
            font=("Consolas", max(8, int(11 * s)), "bold"),
            padx=max(4, int(7 * s)),
            pady=max(1, int(2 * s)),
        )
        self.lbl_price.configure(font=("Consolas", max(12, int(24 * s)), "bold"))
        self.mid_row.pack_configure(pady=(max(2, int(4 * s)), 0))
        self.grip.configure(font=("Segoe UI", max(7, int(10 * s))))
        self.root.geometry("")

    def _restore_state(self) -> bool:
        try:
            pos = json.loads(WIDGET_POS_PATH.read_text(encoding="utf-8"))
            if "scale" in pos:
                self.scale = max(0.5, min(4.0, float(pos["scale"])))
            self._apply_scale(self.scale)
            self.root.geometry(f"+{int(pos['x'])}+{int(pos['y'])}")
            return True
        except Exception:
            return False

    def _save_state(self, x: int | None = None, y: int | None = None) -> None:
        try:
            self.root.update_idletasks()
            px = self.root.winfo_x() if x is None else int(x)
            py = self.root.winfo_y() if y is None else int(y)
            WIDGET_POS_PATH.parent.mkdir(parents=True, exist_ok=True)
            WIDGET_POS_PATH.write_text(
                json.dumps({"x": px, "y": py, "scale": self.scale}), encoding="utf-8"
            )
        except Exception:
            pass

    def _reset_scale(self) -> None:
        self._apply_scale(1.8)
        self._save_state()

    def snap_bottom_right(self) -> None:
        self.root.update_idletasks()
        w = max(self.root.winfo_width(), self.root.winfo_reqwidth())
        h = max(self.root.winfo_height(), self.root.winfo_reqheight())
        _, _, right, bottom = get_work_area()
        x = max(0, right - w - 32)
        y = max(0, bottom - h - 24)
        self.root.geometry(f"+{x}+{y}")
        self._save_state(x, y)

    def _show_menu(self, event: tk.Event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    def _on_press(self, event: tk.Event) -> None:
        if not self.locked.get():
            self._drag_origin = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _on_drag(self, event: tk.Event) -> None:
        if not self.locked.get() and self._drag_origin is not None:
            dx, dy = self._drag_origin
            self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _on_release(self, _event: tk.Event) -> None:
        if not self.locked.get() and self._drag_origin is not None:
            self._drag_origin = None
            self._save_state()

    def _on_resize_press(self, event: tk.Event) -> None:
        self.root.update_idletasks()
        self._resize_origin = (event.x_root, event.y_root, self.scale, max(120, self.root.winfo_width()))

    def _on_resize_drag(self, event: tk.Event) -> None:
        if self._resize_origin is None:
            return
        x0, y0, s0, w0 = self._resize_origin
        delta = (event.x_root - x0) + (event.y_root - y0) * 0.6
        self._apply_scale(s0 * (1.0 + delta / w0))

    def _on_resize_release(self, _event: tk.Event) -> None:
        if self._resize_origin is not None:
            self._resize_origin = None
            self._save_state()

    def _on_wheel(self, event: tk.Event) -> None:
        step = 0.15 if event.delta > 0 else -0.15
        self._apply_scale(self.scale + step)
        self._save_state()

    def _poll(self) -> None:
        try:
            data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            price = float(data["price"])
            chg = float(data["change_pct"])
            threshold = float(data.get("threshold_pct", 1.0))
            src = SRC_LABELS.get(str(data.get("source", "")), "BN永续")
            updated = datetime.strptime(data["updated_at"], "%Y-%m-%d %H:%M:%S")
            stale = (datetime.now() - updated).total_seconds() > 35

            self.lbl_dot.config(fg=COLOR_WARN if stale else COLOR_UP)
            self.lbl_src.config(text=src)
            self.lbl_price.config(text=f"${price:.4f}", fg=COLOR_WARN if stale else FG_MAIN)
            self.lbl_chg.config(
                text=f"5m {chg:+.2f}%",
                fg=COLOR_UP if chg >= 0 else COLOR_DOWN,
                bg=BG_UP if chg >= 0 else BG_DOWN,
            )
            self.root.configure(bg=ALERT_BORDER if chg >= threshold else BORDER)
        except Exception:
            self.lbl_dot.config(fg=COLOR_WARN)
            self.lbl_price.config(text="等待中...", fg=COLOR_WARN)

        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(1000, self._poll)

    def run(self) -> None:
        WIDGET_PID_PATH.parent.mkdir(parents=True, exist_ok=True)
        WIDGET_PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
        self.root.mainloop()


if __name__ == "__main__":
    WldPriceWidget().run()
