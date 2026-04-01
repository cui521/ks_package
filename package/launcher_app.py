from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Callable

import tkinter as tk
from tkinter import BOTH, END, LEFT, RIGHT, Y, filedialog, messagebox, ttk

from .buyer_profile_store import resolve_latest_buyer_profile_path
from .capture_buyer_profile import capture_current_buyer_profile


ROOT = Path(__file__).resolve().parent.parent
SERVER_URL = "http://127.0.0.1:8765"
HEALTH_URL = f"{SERVER_URL}/api/health"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def server_is_running(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return bool(payload.get("ok"))
    except (OSError, ValueError, urllib.error.URLError):
        return False


class LauncherApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("快手买家分析启动台")
        self.geometry("980x700")
        self.minsize(860, 620)
        self.configure(bg="#f3eadc")
        self.option_add("*Font", "{Microsoft YaHei UI} 10")

        self._server_process: subprocess.Popen[bytes] | None = None
        self._server_logs: list[Any] = []
        self._busy = False
        self._action_buttons: list[ttk.Button] = []

        self.profile_var = tk.StringVar(value="最新买家画像: 检查中...")
        self.server_var = tk.StringVar(value="网页服务: 检查中...")

        self._build_ui()
        self.refresh_status()

    def _build_ui(self) -> None:
        hero = tk.Frame(self, bg="#20443a", padx=28, pady=24)
        hero.pack(fill="x", padx=18, pady=(18, 12))

        tk.Label(
            hero,
            text="买家画像抓取 + 网页 UI 启动台",
            bg="#20443a",
            fg="#fff6eb",
            font=("Microsoft YaHei UI", 18, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hero,
            text="先抓当前打开的“买家分析 -> 达人分销”，再进入网页端查询达人，默认会吃最新买家画像。",
            bg="#20443a",
            fg="#d9e8de",
            font=("Microsoft YaHei UI", 10),
        ).pack(anchor="w", pady=(8, 0))

        status_row = tk.Frame(self, bg="#f3eadc")
        status_row.pack(fill="x", padx=18, pady=(0, 12))
        self._build_status_card(status_row, "当前数据", self.profile_var).pack(side=LEFT, fill="x", expand=True)
        self._build_status_card(status_row, "服务状态", self.server_var).pack(
            side=LEFT,
            fill="x",
            expand=True,
            padx=(12, 0),
        )

        actions = tk.Frame(self, bg="#f3eadc")
        actions.pack(fill="x", padx=18)

        self._build_action_card(
            actions,
            title="抓取买家分析",
            desc="自动读取当前打开的快手小店页面，并保存到 buyer_profiles。",
            accent="#b85b34",
            command=self.capture_profile_async,
        ).pack(side=LEFT, fill=BOTH, expand=True)
        self._build_action_card(
            actions,
            title="启动网页 UI",
            desc="启动本地查询面板，输入达人 ID 后直接跑分析。",
            accent="#226a63",
            command=self.start_web_ui_async,
        ).pack(side=LEFT, fill=BOTH, expand=True, padx=12)
        self._build_action_card(
            actions,
            title="抓取后再打开",
            desc="先刷新买家画像，再立刻进入网页端继续分析。",
            accent="#7b4d9d",
            command=self.capture_then_open_async,
        ).pack(side=LEFT, fill=BOTH, expand=True)

        tools = tk.Frame(self, bg="#f3eadc")
        tools.pack(fill="x", padx=18, pady=(12, 12))
        for label, command in [
            ("另存为...", self.capture_with_custom_path_async),
            ("打开 buyer_profiles", self.open_buyer_profiles),
            ("打开网页地址", lambda: webbrowser.open(SERVER_URL)),
        ]:
            button = ttk.Button(tools, text=label, command=command)
            button.pack(side=LEFT, padx=(0 if not self._action_buttons else 8, 0))
            self._action_buttons.append(button)

        log_wrap = tk.Frame(self, bg="#f3eadc")
        log_wrap.pack(fill=BOTH, expand=True, padx=18, pady=(0, 18))

        log_card = tk.Frame(log_wrap, bg="#fffaf2", highlightbackground="#dbc9b1", highlightthickness=1)
        log_card.pack(fill=BOTH, expand=True)

        tk.Label(
            log_card,
            text="运行日志",
            bg="#fffaf2",
            fg="#5d4736",
            font=("Microsoft YaHei UI", 11, "bold"),
            padx=16,
            pady=14,
        ).pack(anchor="w")

        body = tk.Frame(log_card, bg="#fffaf2")
        body.pack(fill=BOTH, expand=True, padx=14, pady=(0, 14))

        scrollbar = ttk.Scrollbar(body, orient="vertical")
        scrollbar.pack(side=RIGHT, fill=Y)

        self.log_text = tk.Text(
            body,
            bg="#fffdf8",
            fg="#3f352b",
            relief="flat",
            padx=12,
            pady=12,
            spacing1=4,
            spacing3=4,
            yscrollcommand=scrollbar.set,
        )
        self.log_text.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.config(command=self.log_text.yview)
        self.log("启动台已就绪。")

    def _build_status_card(self, parent: tk.Widget, title: str, variable: tk.StringVar) -> tk.Frame:
        card = tk.Frame(parent, bg="#fffaf2", highlightbackground="#dbc9b1", highlightthickness=1, padx=16, pady=14)
        tk.Label(card, text=title, bg="#fffaf2", fg="#876d56", font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        tk.Label(
            card,
            textvariable=variable,
            bg="#fffaf2",
            fg="#31271f",
            font=("Microsoft YaHei UI", 11, "bold"),
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        return card

    def _build_action_card(
        self,
        parent: tk.Widget,
        title: str,
        desc: str,
        accent: str,
        command: Callable[[], None],
    ) -> tk.Frame:
        card = tk.Frame(parent, bg="#fffaf2", highlightbackground="#dbc9b1", highlightthickness=1, padx=16, pady=16)
        tk.Frame(card, bg=accent, height=4).pack(fill="x", pady=(0, 14))
        tk.Label(card, text=title, bg="#fffaf2", fg="#2f261f", font=("Microsoft YaHei UI", 12, "bold")).pack(anchor="w")
        tk.Label(
            card,
            text=desc,
            bg="#fffaf2",
            fg="#6a5647",
            wraplength=240,
            justify="left",
        ).pack(anchor="w", pady=(8, 14))
        button = ttk.Button(card, text=title, command=command)
        button.pack(anchor="w")
        self._action_buttons.append(button)
        return card

    def log(self, message: str) -> None:
        self.log_text.insert(END, f"{message}\n")
        self.log_text.see(END)

    def refresh_status(self) -> None:
        latest_profile = resolve_latest_buyer_profile_path()
        if latest_profile.exists():
            self.profile_var.set(f"最新买家画像: {latest_profile.name}")
        else:
            self.profile_var.set("最新买家画像: 尚未生成")

        self.server_var.set("网页服务: 运行中" if server_is_running() else "网页服务: 未启动")
        self.after(3500, self.refresh_status)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        for button in self._action_buttons:
            button.config(state=state)

    def run_async(self, target: Callable[[], None]) -> None:
        if self._busy:
            self.log("当前已有任务在执行，请等这一轮完成。")
            return

        self.set_busy(True)

        def worker() -> None:
            try:
                target()
            except Exception as exc:
                self.after(0, lambda: self.log(f"执行失败: {exc}"))
                self.after(0, lambda: messagebox.showerror("执行失败", str(exc)))
            finally:
                self.after(0, lambda: self.set_busy(False))
                self.after(0, self.refresh_status)

        threading.Thread(target=worker, daemon=True).start()

    def capture_profile_async(self) -> None:
        self.run_async(lambda: self.capture_profile())

    def capture_with_custom_path_async(self) -> None:
        latest = resolve_latest_buyer_profile_path()
        selected = filedialog.asksaveasfilename(
            title="买家画像保存位置",
            defaultextension=".json",
            initialdir=str(ROOT / "buyer_profiles"),
            initialfile=latest.name if latest.exists() else "buyer_profile.json",
            filetypes=[("JSON 文件", "*.json")],
        )
        if not selected:
            return
        self.run_async(lambda: self.capture_profile(output_path=Path(selected)))

    def start_web_ui_async(self) -> None:
        self.run_async(self.start_web_ui)

    def capture_then_open_async(self) -> None:
        self.run_async(self.capture_then_open)

    def capture_profile(self, output_path: Path | None = None) -> None:
        self.after(0, lambda: self.log("开始抓取当前买家分析页面..."))
        result = capture_current_buyer_profile(output_path=output_path)
        profile_path = result["buyer_profile_path"]
        raw_text_path = result["raw_text_path"]
        stat_range = result["profile"].get("stat_range", "")

        self.after(0, lambda: self.log(f"买家画像已保存: {profile_path}"))
        if stat_range:
            self.after(0, lambda: self.log(f"统计周期: {stat_range}"))
        if raw_text_path:
            self.after(0, lambda: self.log(f"原始页面文本已保存: {raw_text_path}"))

    def start_web_ui(self) -> None:
        if server_is_running():
            self.after(0, lambda: self.log(f"网页服务已在运行，直接打开 {SERVER_URL}"))
            webbrowser.open(SERVER_URL)
            return

        self.after(0, lambda: self.log("启动网页服务中..."))
        stdout_handle = open(ROOT / "web_server.out", "a", encoding="utf-8")
        stderr_handle = open(ROOT / "web_server.err", "a", encoding="utf-8")
        self._server_logs.extend([stdout_handle, stderr_handle])
        self._server_process = subprocess.Popen(
            [sys.executable, "-m", "package.web_app", "--open-browser"],
            cwd=str(ROOT),
            stdout=stdout_handle,
            stderr=stderr_handle,
            creationflags=CREATE_NO_WINDOW,
        )

        wait_event = threading.Event()
        for _ in range(20):
            if server_is_running(timeout=1.0):
                self.after(0, lambda: self.log(f"网页服务已启动: {SERVER_URL}"))
                return
            wait_event.wait(0.4)

        raise RuntimeError("网页服务启动超时，请查看 web_server.err")

    def capture_then_open(self) -> None:
        self.capture_profile()
        self.start_web_ui()

    def open_buyer_profiles(self) -> None:
        directory = ROOT / "buyer_profiles"
        directory.mkdir(parents=True, exist_ok=True)
        os.startfile(str(directory))


def main() -> None:
    app = LauncherApp()
    app.mainloop()


if __name__ == "__main__":
    main()
