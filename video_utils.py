"""
视频学习助手 - 视频工具模块
视频文件扫描、时长获取、格式转换等
"""

import os
import re
import subprocess
import struct
from pathlib import Path
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, as_completed


# 支持的视频文件扩展名
VIDEO_EXTENSIONS = {
    ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm",
    ".m4v", ".mpg", ".mpeg", ".ts", ".rmvb", ".rm", ".3gp",
    ".ogv", ".divx", ".vob", ".asf", ".m2ts", ".mts", ".f4v"
}


def is_video_file(file_path: str) -> bool:
    """判断是否为视频文件"""
    ext = os.path.splitext(file_path)[1].lower()
    return ext in VIDEO_EXTENSIONS


def format_duration(seconds: float) -> str:
    """将秒数格式化为 HH:MM:SS 或 MM:SS"""
    if seconds <= 0:
        return "00:00"
    seconds = int(seconds)
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_file_size(size_bytes: int) -> str:
    """格式化文件大小"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / 1024 / 1024:.1f} MB"
    else:
        return f"{size_bytes / 1024 / 1024 / 1024:.2f} GB"


# ==================== 视频时长获取 ====================

def _check_ffprobe() -> bool:
    """检查系统是否安装了 ffprobe"""
    try:
        result = subprocess.run(
            ["ffprobe", "-version"],
            capture_output=True, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False


FFPROBE_AVAILABLE = _check_ffprobe()


def get_video_duration_ffprobe(file_path: str) -> Optional[float]:
    """使用 ffprobe 获取视频时长（秒）"""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", file_path],
            capture_output=True, text=True, timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
        if result.returncode == 0 and result.stdout.strip():
            return float(result.stdout.strip())
    except (subprocess.TimeoutExpired, ValueError, OSError):
        pass
    return None


def get_video_duration_fallback(file_path: str) -> Optional[float]:
    """纯 Python 解析部分格式的视频时长

    支持：MP4/M4V (读取 moov atom)，AVI (读取 dwScale/dwRate)
    这是一个有限的回退方案，推荐安装 ffmpeg
    """
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext in (".mp4", ".m4v", ".mov"):
            return _read_mp4_duration(file_path)
        elif ext == ".avi":
            return _read_avi_duration(file_path)
    except Exception:
        pass
    return None


def _read_mp4_duration(file_path: str) -> Optional[float]:
    """从 MP4/M4V 文件解析时长"""
    try:
        with open(file_path, "rb") as f:
            # 读取文件头，查找 moov atom
            header = f.read(8)
            if len(header) < 8:
                return None

            # 遍历顶层 atoms
            f.seek(0)
            while True:
                data = f.read(8)
                if len(data) < 8:
                    break
                size, atom_type = struct.unpack(">I4s", data)
                if atom_type == b"moov":
                    # 进入 moov atom
                    moov_start = f.tell() - 8
                    moov_data = f.read(size - 8) if size > 8 else f.read()
                    # 在 moov 中找 mvhd
                    idx = moov_data.find(b"mvhd")
                    if idx >= 0 and idx + 24 <= len(moov_data):
                        mvhd = moov_data[idx:idx + 32]
                        version = mvhd[4]
                        if version == 0:
                            timescale = struct.unpack(">I", mvhd[16:20])[0]
                            duration = struct.unpack(">I", mvhd[20:24])[0]
                        elif version == 1:
                            timescale = struct.unpack(">I", mvhd[24:28])[0]
                            duration = struct.unpack(">Q", mvhd[28:36])[0]
                        else:
                            return None
                        if timescale > 0:
                            return duration / timescale
                    break
                elif size <= 8:
                    break
                else:
                    f.seek(size - 8, 1)
    except Exception:
        pass
    return None


def _read_avi_duration(file_path: str) -> Optional[float]:
    """从 AVI 文件解析时长"""
    try:
        with open(file_path, "rb") as f:
            data = f.read(4096)
            idx = data.find(b"avih")
            if idx >= 0 and idx + 64 <= len(data):
                avih = data[idx:idx + 64]
                micro_sec_per_frame = struct.unpack("<I", avih[4:8])[0]
                total_frames = struct.unpack("<I", avih[16:20])[0]
                if micro_sec_per_frame > 0:
                    return (total_frames * micro_sec_per_frame) / 1_000_000
    except Exception:
        pass
    return None


def get_video_duration(file_path: str) -> float:
    """获取视频时长（秒），自动选择最佳方法"""
    # 优先使用 ffprobe
    if FFPROBE_AVAILABLE:
        dur = get_video_duration_ffprobe(file_path)
        if dur is not None:
            return dur

    # 回退方案
    dur = get_video_duration_fallback(file_path)
    if dur is not None:
        return dur

    return 0.0


# ==================== 文件夹扫描 ====================

def scan_folder(folder_path: str, progress_callback=None) -> list[dict]:
    """扫描文件夹中的所有视频文件，返回视频信息列表"""
    videos = []
    all_video_files = []

    # 先收集所有视频文件路径
    for root, dirs, files in os.walk(folder_path):
        # 跳过隐藏文件夹
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for file in files:
            if not file.startswith(".") and is_video_file(file):
                full_path = os.path.join(root, file)
                file_size = os.path.getsize(full_path)
                all_video_files.append((full_path, file, file_size))

    total = len(all_video_files)

    # 使用线程池并行获取时长
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {}
        for full_path, file_name, file_size in all_video_files:
            future = executor.submit(get_video_duration, full_path)
            futures[future] = (full_path, file_name, file_size)

        for i, future in enumerate(as_completed(futures)):
            full_path, file_name, file_size = futures[future]
            try:
                duration = future.result(timeout=60)
            except Exception:
                duration = 0.0

            videos.append({
                "file_path": full_path,
                "file_name": file_name,
                "file_size": file_size,
                "duration_seconds": duration,
            })

            if progress_callback:
                progress_callback(i + 1, total)

    return videos


def get_folder_total_duration(folder_path: str) -> float:
    """快速计算文件夹中所有视频的总时长"""
    total = 0.0
    for root, dirs, files in os.walk(folder_path):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for file in files:
            if not file.startswith(".") and is_video_file(file):
                full_path = os.path.join(root, file)
                total += get_video_duration(full_path)
    return total
