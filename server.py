"""
视频学习助手 V2 - 后端服务器
纯 Python 标准库实现，零外部依赖
"""

import os
import sys
import json
import time
import threading
import subprocess
import webbrowser
from pathlib import Path
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timedelta

# Windows UTF-8 编码修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# 添加当前目录到路径
APP_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(APP_DIR))

from database import DatabaseManager
from video_utils import (
    scan_folder, get_video_duration, get_folder_total_duration,
    format_duration, format_file_size, is_video_file, FFPROBE_AVAILABLE
)

PORT = 8765
HOST = "127.0.0.1"
STATIC_DIR = APP_DIR / "static"


class APIHandler(SimpleHTTPRequestHandler):
    """处理静态文件和 API 请求"""

    db: DatabaseManager = None

    def __init__(self, *args, **kwargs):
        # 设置静态文件目录
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    # ==================== 请求分发 ====================

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            self._handle_api_get(path, parse_qs(parsed.query))
        elif path == "/" or path == "":
            self.send_response(302)
            self.send_header("Location", "/index.html")
            self.end_headers()
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            body = self._read_body()
            self._handle_api_post(path, body)
        else:
            self.send_error(404)

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            body = self._read_body()
            self._handle_api_put(path, body)
        else:
            self.send_error(404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            self._handle_api_delete(path, parse_qs(parsed.query))
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    # ==================== API 路由 ====================

    def _handle_api_get(self, path, params):
        try:
            if path == "/api/status":
                self._json({"ok": True, "ffprobe": FFPROBE_AVAILABLE})

            elif path == "/api/folders":
                self._json(self.db.get_folders())

            elif path == "/api/videos":
                folder_id = params.get("folder_id", [None])[0]
                if folder_id:
                    folder_id = int(folder_id) if folder_id != "null" else None
                status = params.get("status", ["all"])[0]
                if status == "all":
                    status = None
                search = params.get("search", [""])[0]
                sort_by = params.get("sort_by", ["file_name"])[0]
                sort_desc = params.get("sort_desc", ["false"])[0] == "true"
                self._json(self.db.get_videos(
                    folder_id=folder_id, status_filter=status,
                    search=search, sort_by=sort_by, sort_desc=sort_desc
                ))

            elif path.startswith("/api/videos/") and path.endswith("/records"):
                video_id = int(path.split("/")[3])
                self._json(self.db.get_watch_records(video_id=video_id))

            elif path.startswith("/api/videos/"):
                video_id = int(path.split("/")[3])
                video = self.db.get_video(video_id)
                if video:
                    self._json(video)
                else:
                    self.send_error(404, "Video not found")

            elif path == "/api/statistics":
                self._json(self.db.get_statistics())

            elif path == "/api/statistics/daily":
                days = int(params.get("days", [30])[0])
                self._json(self.db.get_daily_study_time(days))

            elif path == "/api/records":
                date_from = params.get("from", [None])[0]
                date_to = params.get("to", [None])[0]
                limit = int(params.get("limit", [500])[0])
                self._json(self.db.get_watch_records(
                    date_from=date_from, date_to=date_to, limit=limit
                ))

            elif path == "/api/folder-scan-preview":
                folder_path = params.get("path", [""])[0]
                if folder_path and os.path.isdir(folder_path):
                    total_dur = get_folder_total_duration(folder_path)
                    self._json({"path": folder_path, "total_duration": total_dur})
                else:
                    self._json({"error": "Invalid path"}, 400)

            else:
                self.send_error(404)

        except Exception as e:
            self._json({"error": str(e)}, 500)

    def _handle_api_post(self, path, body):
        try:
            if path == "/api/folders":
                folder_path = body.get("path", "")
                alias = body.get("alias", "")
                if not folder_path or not os.path.isdir(folder_path):
                    self._json({"error": "Invalid folder path"}, 400)
                    return
                fid = self.db.add_folder(folder_path, alias)
                self._json({"id": fid, "path": folder_path})

            elif path.startswith("/api/folders/") and path.endswith("/scan"):
                folder_id = int(path.split("/")[3])
                folders = self.db.get_folders()
                folder_info = next((f for f in folders if f["id"] == folder_id), None)
                if not folder_info:
                    self._json({"error": "Folder not found"}, 404)
                    return
                self._run_scan(folder_id, folder_info["path"])
                self._json({"ok": True, "message": "Scan started"})

            elif path == "/api/open-file":
                file_path = body.get("path", "")
                if file_path and os.path.exists(file_path):
                    self._open_file(file_path)
                    self._json({"ok": True})
                else:
                    self._json({"error": "File not found"}, 404)

            elif path == "/api/open-folder":
                folder_path = body.get("path", "")
                if folder_path and os.path.isdir(folder_path):
                    self._open_file(folder_path)
                    self._json({"ok": True})
                else:
                    self._json({"error": "Folder not found"}, 404)

            elif path == "/api/record-watch":
                video_id = body.get("video_id")
                watch_sec = body.get("watch_seconds", 0)
                start_time = body.get("start_time", "")
                end_time = body.get("end_time", "")
                if video_id and watch_sec > 5:
                    self.db.record_watch(video_id, watch_sec)
                    self.db.add_watch_record(video_id, start_time, end_time, watch_sec)
                    video = self.db.get_video(video_id)
                    self._json({
                        "ok": True,
                        "recorded_seconds": watch_sec,
                        "is_now_watched": video["is_watched"] if video else False,
                        "total_watch_time": video["total_watch_time"] if video else 0,
                    })
                else:
                    self._json({"ok": False, "reason": "Watch time too short"})

            elif path == "/api/record-open":
                video_id = body.get("video_id")
                if video_id:
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    self.db.conn.execute(
                        "UPDATE videos SET last_opened=?, first_opened=COALESCE(first_opened, ?), "
                        "watch_count=watch_count+1 WHERE id=?",
                        (now, now, video_id)
                    )
                    self.db.conn.commit()
                    self._json({"ok": True})

            else:
                self.send_error(404)

        except Exception as e:
            self._json({"error": str(e)}, 500)

    def _handle_api_put(self, path, body):
        try:
            if path.startswith("/api/videos/") and path.endswith("/mark"):
                video_id = int(path.split("/")[3])
                watched = body.get("watched", True)
                self.db.mark_watched(video_id, watched)
                self._json({"ok": True})

            elif path.startswith("/api/videos/") and path.endswith("/reset"):
                video_id = int(path.split("/")[3])
                self.db.reset_progress(video_id)
                self._json({"ok": True})

            elif path.startswith("/api/videos/") and path.endswith("/notes"):
                video_id = int(path.split("/")[3])
                notes = body.get("notes", "")
                self.db.update_notes(video_id, notes)
                self._json({"ok": True})

            elif path.startswith("/api/folders/") and path.endswith("/alias"):
                folder_id = int(path.split("/")[3])
                alias = body.get("alias", "")
                self.db.update_folder_alias(folder_id, alias)
                self._json({"ok": True})

            elif path == "/api/batch-mark":
                video_ids = body.get("video_ids", [])
                watched = body.get("watched", True)
                folder_id = body.get("folder_id")
                status = body.get("status_filter")

                if video_ids:
                    targets = video_ids
                else:
                    videos = self.db.get_videos(
                        folder_id=folder_id,
                        status_filter=status if status != "all" else None
                    )
                    targets = [v["id"] for v in videos]

                for vid in targets:
                    self.db.mark_watched(vid, watched)
                self._json({"ok": True, "count": len(targets)})

            else:
                self.send_error(404)

        except Exception as e:
            self._json({"error": str(e)}, 500)

    def _handle_api_delete(self, path, params):
        try:
            if path.startswith("/api/folders/"):
                folder_id = int(path.split("/")[3])
                self.db.remove_folder(folder_id)
                self._json({"ok": True})

            elif path.startswith("/api/videos/"):
                video_id = int(path.split("/")[3])
                self.db.remove_video(video_id)
                self._json({"ok": True})

            else:
                self.send_error(404)

        except Exception as e:
            self._json({"error": str(e)}, 500)

    # ==================== 辅助方法 ====================

    def _read_body(self) -> dict:
        """读取 JSON 请求体"""
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def _json(self, data, status=200):
        """发送 JSON 响应"""
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _send_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _run_scan(self, folder_id: int, folder_path: str):
        """异步扫描文件夹"""
        def scan():
            try:
                videos = scan_folder(folder_path)
                existing_paths = {v["file_path"] for v in videos}
                for v in videos:
                    self.db.add_video(
                        folder_id, v["file_path"], v["file_name"],
                        v["file_size"], v["duration_seconds"]
                    )
                self.db.remove_missing_videos(folder_id, existing_paths)
            except Exception as e:
                print(f"Scan error: {e}")

        threading.Thread(target=scan, daemon=True).start()

    @staticmethod
    def _open_file(path):
        """跨平台打开文件"""
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            print(f"Open error: {e}")

    def log_message(self, format, *args):
        """Suppress static file logs, only show API calls"""
        msg = args[0] if args else ""
        if "/api/" in str(msg):
            print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


def main():
    """启动服务器"""
    # 初始化数据库
    APIHandler.db = DatabaseManager()

    # 启动 HTTP 服务器
    server = HTTPServer((HOST, PORT), APIHandler)

    border = "=" * 50
    print()
    print(f"  {border}")
    print(f"     Video Study Assistant V2")
    print(f"     http://{HOST}:{PORT}")
    print(f"  {border}")
    print()
    print(f"  App dir: {APP_DIR}")
    print(f"  ffprobe : {'available' if FFPROBE_AVAILABLE else 'not found (optional)'}")
    print()
    print("  Press Ctrl+C to stop")
    print()

    # 自动打开浏览器
    def open_browser():
        time.sleep(1)
        webbrowser.open(f"http://{HOST}:{PORT}")

    threading.Thread(target=open_browser, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n\n  Server stopped.")
        APIHandler.db.close()
        server.server_close()


if __name__ == "__main__":
    main()
