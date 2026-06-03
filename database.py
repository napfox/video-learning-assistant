"""
视频学习助手 - 数据库模块
SQLite 数据库管理，存储文件夹、视频信息、学习记录
"""

import sqlite3
import os
from datetime import datetime, timedelta
from typing import Optional


DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "study_assistant.db")


class DatabaseManager:
    """数据库管理器，封装所有数据库操作"""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.conn: Optional[sqlite3.Connection] = None
        self.init_db()

    # ==================== 初始化 ====================

    def init_db(self):
        """初始化数据库，创建表结构"""
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        cursor = self.conn.cursor()

        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS folders (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                path        TEXT    UNIQUE NOT NULL,
                alias       TEXT    DEFAULT '',
                added_date  TEXT    NOT NULL
            );

            CREATE TABLE IF NOT EXISTS videos (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                folder_id         INTEGER,
                file_path         TEXT    UNIQUE NOT NULL,
                file_name         TEXT    NOT NULL,
                file_size         INTEGER DEFAULT 0,
                duration_seconds  REAL    DEFAULT 0,
                total_watch_time  REAL    DEFAULT 0,
                is_watched        INTEGER DEFAULT 0,
                first_opened      TEXT,
                last_opened       TEXT,
                watch_count       INTEGER DEFAULT 0,
                notes             TEXT    DEFAULT '',
                FOREIGN KEY (folder_id) REFERENCES folders(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS watch_records (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id          INTEGER NOT NULL,
                start_time        TEXT    NOT NULL,
                end_time          TEXT,
                duration_seconds  REAL    DEFAULT 0,
                completed         INTEGER DEFAULT 0,
                FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_videos_folder    ON videos(folder_id);
            CREATE INDEX IF NOT EXISTS idx_videos_watched   ON videos(is_watched);
            CREATE INDEX IF NOT EXISTS idx_records_video    ON watch_records(video_id);
            CREATE INDEX IF NOT EXISTS idx_records_date     ON watch_records(start_time);
        """)

        self.conn.commit()

    # ==================== 文件夹操作 ====================

    def add_folder(self, path: str, alias: str = "") -> int:
        """添加监控文件夹，返回文件夹ID"""
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT OR IGNORE INTO folders (path, alias, added_date) VALUES (?, ?, ?)",
            (path, alias, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        self.conn.commit()
        if alias:
            cursor.execute("UPDATE folders SET alias=? WHERE path=?", (alias, path))
            self.conn.commit()
        cursor.execute("SELECT id FROM folders WHERE path=?", (path,))
        row = cursor.fetchone()
        return row[0] if row else -1

    def get_folders(self) -> list[dict]:
        """获取所有文件夹"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT f.id, f.path, f.alias, f.added_date,
                   COUNT(v.id) AS total_videos,
                   SUM(CASE WHEN v.is_watched=1 THEN 1 ELSE 0 END) AS watched_videos,
                   SUM(v.duration_seconds) AS total_duration
            FROM folders f
            LEFT JOIN videos v ON v.folder_id = f.id
            GROUP BY f.id
            ORDER BY f.added_date DESC
        """)
        cols = ["id", "path", "alias", "added_date", "total_videos", "watched_videos", "total_duration"]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]

    def remove_folder(self, folder_id: int):
        """删除文件夹及其所有视频和记录（级联删除）"""
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM folders WHERE id=?", (folder_id,))
        self.conn.commit()

    def update_folder_alias(self, folder_id: int, alias: str):
        """更新文件夹别名"""
        self.conn.execute("UPDATE folders SET alias=? WHERE id=?", (alias, folder_id))
        self.conn.commit()

    # ==================== 视频操作 ====================

    def add_video(self, folder_id: int, file_path: str, file_name: str,
                  file_size: int = 0, duration_seconds: float = 0) -> int:
        """添加或更新视频，返回视频ID"""
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT INTO videos (folder_id, file_path, file_name, file_size, duration_seconds)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(file_path) DO UPDATE SET
                folder_id=excluded.folder_id,
                file_name=excluded.file_name,
                file_size=excluded.file_size,
                duration_seconds=excluded.duration_seconds
        """, (folder_id, file_path, file_name, file_size, duration_seconds))
        self.conn.commit()
        cursor.execute("SELECT id FROM videos WHERE file_path=?", (file_path,))
        row = cursor.fetchone()
        return row[0] if row else -1

    def get_videos(self, folder_id: Optional[int] = None,
                   status_filter: Optional[str] = None,
                   search: str = "",
                   sort_by: str = "file_name",
                   sort_desc: bool = False) -> list[dict]:
        """获取视频列表，支持筛选、搜索、排序"""
        cursor = self.conn.cursor()
        query = """
            SELECT v.id, v.folder_id, v.file_path, v.file_name, v.file_size,
                   v.duration_seconds, v.total_watch_time, v.is_watched,
                   v.first_opened, v.last_opened, v.watch_count, v.notes,
                   f.path AS folder_path, f.alias AS folder_alias
            FROM videos v
            LEFT JOIN folders f ON v.folder_id = f.id
            WHERE 1=1
        """
        params: list = []

        if folder_id is not None:
            query += " AND v.folder_id = ?"
            params.append(folder_id)

        if status_filter == "watched":
            query += " AND v.is_watched = 1"
        elif status_filter == "unwatched":
            query += " AND v.is_watched = 0 AND v.total_watch_time = 0"
        elif status_filter == "in_progress":
            query += " AND v.is_watched = 0 AND v.total_watch_time > 0"

        if search:
            query += " AND v.file_name LIKE ?"
            params.append(f"%{search}%")

        # 安全排序
        allowed_sorts = {
            "file_name", "duration_seconds", "total_watch_time",
            "last_opened", "watch_count", "file_size", "is_watched"
        }
        if sort_by not in allowed_sorts:
            sort_by = "file_name"
        direction = "DESC" if sort_desc else "ASC"
        query += f" ORDER BY v.{sort_by} {direction}"

        cursor.execute(query, params)
        cols = ["id", "folder_id", "file_path", "file_name", "file_size",
                "duration_seconds", "total_watch_time", "is_watched",
                "first_opened", "last_opened", "watch_count", "notes",
                "folder_path", "folder_alias"]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]

    def get_video(self, video_id: int) -> Optional[dict]:
        """获取单个视频详情"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT v.*, f.path AS folder_path, f.alias AS folder_alias
            FROM videos v LEFT JOIN folders f ON v.folder_id = f.id
            WHERE v.id = ?
        """, (video_id,))
        row = cursor.fetchone()
        if not row:
            return None
        cols = ["id", "folder_id", "file_path", "file_name", "file_size",
                "duration_seconds", "total_watch_time", "is_watched",
                "first_opened", "last_opened", "watch_count", "notes",
                "folder_path", "folder_alias"]
        return dict(zip(cols, row))

    def record_watch(self, video_id: int, watch_seconds: float):
        """记录观看时间，并自动判断是否已看完（>=50%）"""
        cursor = self.conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            UPDATE videos SET
                total_watch_time = total_watch_time + ?,
                last_opened = ?,
                first_opened = CASE WHEN first_opened IS NULL THEN ? ELSE first_opened END,
                watch_count = watch_count + 1,
                is_watched = CASE
                    WHEN duration_seconds > 0
                         AND (total_watch_time + ?) >= duration_seconds * 0.5
                    THEN 1 ELSE is_watched
                END
            WHERE id = ?
        """, (watch_seconds, now, now, watch_seconds, video_id))
        self.conn.commit()

    def add_watch_record(self, video_id: int, start_time: str,
                         end_time: str, duration_seconds: float):
        """添加一条观看记录"""
        self.conn.execute("""
            INSERT INTO watch_records (video_id, start_time, end_time, duration_seconds)
            VALUES (?, ?, ?, ?)
        """, (video_id, start_time, end_time, duration_seconds))
        self.conn.commit()

    def mark_watched(self, video_id: int, watched: bool = True):
        """手动标记为已看/未看"""
        val = 1 if watched else 0
        self.conn.execute("UPDATE videos SET is_watched=? WHERE id=?", (val, video_id))
        self.conn.commit()

    def reset_progress(self, video_id: int):
        """重置学习进度"""
        self.conn.execute("""
            UPDATE videos SET total_watch_time=0, is_watched=0,
            first_opened=NULL, last_opened=NULL, watch_count=0
            WHERE id=?
        """, (video_id,))
        self.conn.commit()

    def update_notes(self, video_id: int, notes: str):
        """更新视频备注"""
        self.conn.execute("UPDATE videos SET notes=? WHERE id=?", (notes, video_id))
        self.conn.commit()

    def remove_video(self, video_id: int):
        """删除视频记录"""
        self.conn.execute("DELETE FROM videos WHERE id=?", (video_id,))
        self.conn.commit()

    def remove_missing_videos(self, folder_id: int, existing_paths: set):
        """删除不在文件夹中的视频记录"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, file_path FROM videos WHERE folder_id=?", (folder_id,))
        for vid, path in cursor.fetchall():
            if path not in existing_paths:
                self.conn.execute("DELETE FROM videos WHERE id=?", (vid,))
        self.conn.commit()

    # ==================== 学习记录操作 ====================

    def get_watch_records(self, date_from: Optional[str] = None,
                          date_to: Optional[str] = None,
                          video_id: Optional[int] = None,
                          limit: int = 500) -> list[dict]:
        """获取学习记录"""
        cursor = self.conn.cursor()
        query = """
            SELECT wr.id, wr.video_id, wr.start_time, wr.end_time,
                   wr.duration_seconds, wr.completed,
                   v.file_name, v.file_path
            FROM watch_records wr
            LEFT JOIN videos v ON wr.video_id = v.id
            WHERE 1=1
        """
        params: list = []

        if date_from:
            query += " AND wr.start_time >= ?"
            params.append(date_from)
        if date_to:
            query += " AND wr.start_time <= ?"
            params.append(date_to + " 23:59:59")
        if video_id is not None:
            query += " AND wr.video_id = ?"
            params.append(video_id)

        query += " ORDER BY wr.start_time DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        cols = ["id", "video_id", "start_time", "end_time", "duration_seconds",
                "completed", "file_name", "file_path"]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]

    # ==================== 统计 ====================

    def get_statistics(self) -> dict:
        """获取总体统计数据"""
        cursor = self.conn.cursor()

        # 总览
        cursor.execute("SELECT COUNT(*) FROM videos")
        total_videos = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM videos WHERE is_watched=1")
        watched_videos = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(duration_seconds), 0) FROM videos")
        total_duration = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(total_watch_time), 0) FROM videos")
        total_watch_time = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM watch_records")
        total_records = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(DISTINCT video_id) FROM watch_records")
        videos_started = cursor.fetchone()[0]

        # 今日学习时间
        today = datetime.now().strftime("%Y-%m-%d")
        cursor.execute("""
            SELECT COALESCE(SUM(duration_seconds), 0)
            FROM watch_records WHERE start_time >= ?
        """, (today,))
        today_time = cursor.fetchone()[0]

        # 本周学习时间
        week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        cursor.execute("""
            SELECT COALESCE(SUM(duration_seconds), 0)
            FROM watch_records WHERE start_time >= ?
        """, (week_ago,))
        week_time = cursor.fetchone()[0]

        # 学习天数
        cursor.execute("""
            SELECT COUNT(DISTINCT DATE(start_time)) FROM watch_records
        """)
        study_days = cursor.fetchone()[0]

        # 连续学习天数
        cursor.execute("""
            SELECT DISTINCT DATE(start_time) FROM watch_records
            ORDER BY DATE(start_time) DESC
        """)
        dates = [row[0] for row in cursor.fetchall()]
        streak = self._calc_streak(dates)

        # 最常学习的时段
        cursor.execute("""
            SELECT CAST(strftime('%H', start_time) AS INTEGER) AS hour,
                   COUNT(*) AS cnt
            FROM watch_records
            GROUP BY hour ORDER BY cnt DESC LIMIT 3
        """)
        peak_hours = [(row[0], row[1]) for row in cursor.fetchall()]

        return {
            "total_videos": total_videos,
            "watched_videos": watched_videos,
            "completion_rate": round(watched_videos / total_videos * 100, 1) if total_videos > 0 else 0,
            "total_duration": total_duration,
            "total_watch_time": total_watch_time,
            "total_records": total_records,
            "videos_started": videos_started,
            "today_time": today_time,
            "week_time": week_time,
            "study_days": study_days,
            "streak": streak,
            "peak_hours": peak_hours,
        }

    def get_daily_study_time(self, days: int = 30) -> list[dict]:
        """获取每日学习时间"""
        cursor = self.conn.cursor()
        start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        cursor.execute("""
            SELECT DATE(start_time) AS day,
                   SUM(duration_seconds) AS total_sec,
                   COUNT(*) AS sessions
            FROM watch_records
            WHERE start_time >= ?
            GROUP BY day ORDER BY day ASC
        """, (start,))
        return [{"day": row[0], "total_sec": row[1], "sessions": row[2]}
                for row in cursor.fetchall()]

    def get_folder_stats(self, folder_id: int) -> dict:
        """获取单个文件夹的统计"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN is_watched=1 THEN 1 ELSE 0 END) AS watched,
                   COALESCE(SUM(duration_seconds), 0) AS total_dur,
                   COALESCE(SUM(total_watch_time), 0) AS watch_time
            FROM videos WHERE folder_id = ?
        """, (folder_id,))
        row = cursor.fetchone()
        return {
            "total": row[0], "watched": row[1],
            "total_duration": row[2], "watch_time": row[3]
        }

    @staticmethod
    def _calc_streak(dates: list[str]) -> int:
        """计算连续学习天数"""
        if not dates:
            return 0
        today = datetime.now().date()
        streak = 0
        check = today
        date_set = set(dates)
        while str(check) in date_set:
            streak += 1
            check -= timedelta(days=1)
        # 如果今天还没学，从昨天开始算
        if streak == 0 and str(today - timedelta(days=1)) in date_set:
            check = today - timedelta(days=1)
            while str(check) in date_set:
                streak += 1
                check -= timedelta(days=1)
        return streak

    # ==================== 工具方法 ====================

    def close(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()

    def vacuum(self):
        """优化数据库"""
        self.conn.execute("VACUUM")
