import argparse
import json
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import date, datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .buyer_profile_store import resolve_latest_buyer_profile_path
from .build_web_report import (
    DEFAULT_OUTPUT_DIR,
    build_data_script,
    build_report_data,
    build_report_data_from_objects,
    get_default_match_result_path,
    load_json,
    write_text,
)
from .buyer_promoter_match import analyze_promoters_against_buyer_profile
from .promoter import PromoterX
from .users import User


ROOT = Path(__file__).resolve().parent.parent
PATH_USERS_JSON = ROOT / "users.json"
PATH_PROMOTERS = ROOT / "promoters"
STATIC_DIR = DEFAULT_OUTPUT_DIR

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
LOCAL_CACHE_MAX_AGE_DAYS = 10

TASKS: dict[str, dict[str, Any]] = {}
TASK_LOCK = threading.Lock()


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def ensure_static_report_seed() -> None:
    report_js_path = STATIC_DIR / "report-data.js"
    buyer_profile_path = resolve_latest_buyer_profile_path()
    match_result_path = get_default_match_result_path(buyer_profile_path)

    if match_result_path and buyer_profile_path.exists():
        payload = build_report_data(buyer_profile_path, match_result_path)
    elif buyer_profile_path.exists():
        payload = build_report_data_from_objects(load_json(buyer_profile_path), {})
    elif report_js_path.exists():
        return
    else:
        raise FileNotFoundError("buyer profile not found")
    write_text(report_js_path, build_data_script(payload))


def load_default_user_name() -> str:
    users = load_json(PATH_USERS_JSON)
    if not isinstance(users, dict) or not users:
        raise ValueError("users.json 中没有可用账号，请先配置登录用户")

    return str(next(iter(users.keys())))


def normalize_ids(raw_items: list[str]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    separators = ["\n", "\r", "\t", ",", "，", ";", "；", " "]

    for raw in raw_items:
        text = str(raw or "")
        for separator in separators:
            text = text.replace(separator, "\n")
        for part in text.splitlines():
            value = part.strip()
            if not value or value in seen:
                continue
            seen.add(value)
            values.append(value)
    return values


def build_promoter_index() -> dict[str, Path]:
    index: dict[str, Path] = {}
    for path in PATH_PROMOTERS.glob("*.json"):
        try:
            data = load_json(path)
        except Exception:
            continue

        query_info = data.get("查询信息") if isinstance(data, dict) else {}
        promoter_info = data.get("达人信息") if isinstance(data, dict) else {}
        keys = [
            path.stem,
            str((query_info or {}).get("输入ID", "")).strip(),
            str((query_info or {}).get("达人链接ID", "")).strip(),
            str((query_info or {}).get("页面快手ID", "")).strip(),
            str((promoter_info or {}).get("快手ID", "")).strip(),
        ]
        for key in keys:
            if key:
                index.setdefault(key, path)
    return index


def resolve_saved_promoter_ids(query_ids: list[str]) -> list[str]:
    index = build_promoter_index()
    resolved_ids: list[str] = []
    seen: set[str] = set()
    for query_id in query_ids:
        path = index.get(query_id)
        if path is None:
            continue
        promoter_id = path.stem
        if promoter_id in seen:
            continue
        seen.add(promoter_id)
        resolved_ids.append(promoter_id)
    return resolved_ids


def parse_iso_date(value: str) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def get_promoter_cache_date(path: Path) -> date | None:
    try:
        data = load_json(path)
    except Exception:
        data = {}

    promoter_info = data.get("达人信息") if isinstance(data, dict) else {}
    updated_at = parse_iso_date(str((promoter_info or {}).get("数据更新于", "")).strip())
    if updated_at is not None:
        return updated_at

    try:
        return datetime.fromtimestamp(path.stat().st_mtime).date()
    except OSError:
        return None


def resolve_cache_candidates(
    query_ids: list[str],
    max_age_days: int = LOCAL_CACHE_MAX_AGE_DAYS,
) -> tuple[list[str], list[str]]:
    index = build_promoter_index()
    reusable_promoter_ids: list[str] = []
    refresh_query_ids: list[str] = []
    seen_promoter_ids: set[str] = set()

    today_value = date.today()
    for query_id in query_ids:
        path = index.get(query_id)
        if path is None:
            refresh_query_ids.append(query_id)
            continue

        cache_date = get_promoter_cache_date(path)
        age_days = (today_value - cache_date).days if cache_date is not None else max_age_days + 1
        if age_days > max_age_days:
            refresh_query_ids.append(query_id)
            continue

        promoter_id = path.stem
        if promoter_id in seen_promoter_ids:
            continue
        seen_promoter_ids.add(promoter_id)
        reusable_promoter_ids.append(promoter_id)

    return reusable_promoter_ids, refresh_query_ids


def task_snapshot(task_id: str) -> dict[str, Any]:
    with TASK_LOCK:
        task = TASKS[task_id]
        return json.loads(json.dumps(task, ensure_ascii=False))


def update_task(task_id: str, **fields: Any) -> None:
    with TASK_LOCK:
        task = TASKS[task_id]
        task.update(fields)
        task["updatedAt"] = now_text()


def has_running_task() -> bool:
    with TASK_LOCK:
        return any(task.get("status") in {"queued", "running"} for task in TASKS.values())


def create_task(ids: list[str], ignore_valid: bool) -> dict[str, Any]:
    task_id = uuid.uuid4().hex[:12]
    task = {
        "taskId": task_id,
        "status": "queued",
        "stage": "等待执行",
        "submittedIds": ids,
        "ignoreValid": ignore_valid,
        "createdAt": now_text(),
        "updatedAt": now_text(),
        "result": None,
        "error": "",
    }
    with TASK_LOCK:
        TASKS[task_id] = task
    return task


def run_query_task(task_id: str, ids: list[str], ignore_valid: bool) -> None:
    try:
        reusable_promoter_ids, refresh_query_ids = resolve_cache_candidates(ids) if ignore_valid else ([], ids)
        if refresh_query_ids:
            update_task(task_id, status="running", stage="准备抓取达人数据")

            user_name = load_default_user_name()
            promoter_x = PromoterX(refresh_query_ids, [User(user_name)])
            promoter_x.get(
                wait=4,
                keep_page_num=6,
                ignore_valid=ignore_valid,
                batch_pause_every=3,
                batch_pause_seconds=5,
            )

            update_task(task_id, stage="整理有效达人")
            selected_promoter_ids = resolve_saved_promoter_ids(ids)
        else:
            selected_promoter_ids = reusable_promoter_ids
            update_task(
                task_id,
                status="running",
                stage=f"复用 {LOCAL_CACHE_MAX_AGE_DAYS} 天内本地达人数据",
            )

        if not selected_promoter_ids:
            raise ValueError("没有找到可用的达人数据，请检查输入 ID 是否有效或登录是否失效")

        buyer_profile_path = resolve_latest_buyer_profile_path()
        output_stem = (
            f"{buyer_profile_path.stem}_web_{time.strftime('%Y%m%d_%H%M%S', time.localtime())}"
        )
        update_task(task_id, stage="按买家画像执行 AI 重排")
        match_result, json_path, md_path = analyze_promoters_against_buyer_profile(
            buyer_profile_path,
            selected_ids=selected_promoter_ids,
            output_stem=output_stem,
        )

        update_task(task_id, stage="生成网页报告")
        buyer_profile = load_json(buyer_profile_path)
        report_data = build_report_data_from_objects(buyer_profile, match_result)
        write_text(STATIC_DIR / "report-data.js", build_data_script(report_data))

        update_task(
            task_id,
            status="completed",
            stage="完成",
            result={
                "resolvedPromoterIds": selected_promoter_ids,
                "reportData": report_data,
                "output": {
                    "json": str(json_path) if json_path else "",
                    "markdown": str(md_path) if md_path else "",
                },
            },
        )
    except Exception as exc:
        update_task(
            task_id,
            status="error",
            stage="执行失败",
            error=f"{exc}\n{traceback.format_exc()}",
        )


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[web] {self.address_string()} - {format % args}")

    def _json_response(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._json_response(
                {
                    "ok": True,
                    "serverTime": now_text(),
                    "hasRunningTask": has_running_task(),
                }
            )
            return

        if parsed.path.startswith("/api/tasks/"):
            task_id = parsed.path.rsplit("/", 1)[-1]
            if task_id not in TASKS:
                self._json_response({"ok": False, "error": "task not found"}, status=HTTPStatus.NOT_FOUND)
                return
            self._json_response({"ok": True, "task": task_snapshot(task_id)})
            return

        if parsed.path in {"", "/"}:
            self.path = "/index.html"
        else:
            self.path = parsed.path
        return super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/query":
            self._json_response({"ok": False, "error": "not found"}, status=HTTPStatus.NOT_FOUND)
            return

        try:
            payload = self._read_json_body()
        except Exception:
            self._json_response({"ok": False, "error": "invalid json body"}, status=HTTPStatus.BAD_REQUEST)
            return

        ids = normalize_ids(payload.get("ids", []))
        ignore_valid = bool(payload.get("ignoreValid", True))

        if not ids:
            self._json_response({"ok": False, "error": "请先输入至少一个达人 ID"}, status=HTTPStatus.BAD_REQUEST)
            return

        if has_running_task():
            self._json_response(
                {"ok": False, "error": "当前已有任务在执行，等这轮跑完再提交新的 ID"},
                status=HTTPStatus.CONFLICT,
            )
            return

        task = create_task(ids=ids, ignore_valid=ignore_valid)
        thread = threading.Thread(
            target=run_query_task,
            args=(task["taskId"], ids, ignore_valid),
            daemon=True,
        )
        thread.start()

        self._json_response({"ok": True, "task": task}, status=HTTPStatus.ACCEPTED)


def serve(host: str, port: int, open_browser: bool) -> None:
    ensure_static_report_seed()
    httpd = ReusableThreadingHTTPServer((host, port), AppHandler)
    url = f"http://{host}:{port}"
    print(f"Web report server running at {url}")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    httpd.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local web UI for promoter analysis.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Host to bind.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port to bind.")
    parser.add_argument("--open-browser", action="store_true", help="Open the browser automatically.")
    args = parser.parse_args()
    serve(host=args.host, port=args.port, open_browser=args.open_browser)


if __name__ == "__main__":
    main()
