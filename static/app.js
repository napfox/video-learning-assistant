/**
 * 视频学习助手 V2 - 前端逻辑
 */

// ==================== 全局状态 ====================
const state = {
    currentView: 'videos',
    currentFolderId: null,
    filterStatus: 'all',
    searchText: '',
    sortBy: 'file_name',
    sortDesc: false,

    // 计时器
    timer: {
        videoId: null,
        videoName: '',
        running: false,
        paused: false,
        seconds: 0,
        startTime: '',
        intervalId: null,
    }
};

// ==================== API 客户端 ====================
const api = {
    async get(path) {
        const res = await fetch(`/api${path}`);
        if (!res.ok) throw new Error(await res.text());
        return res.json();
    },
    async post(path, data = {}) {
        const res = await fetch(`/api${path}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });
        if (!res.ok) throw new Error(await res.text());
        return res.json();
    },
    async put(path, data = {}) {
        const res = await fetch(`/api${path}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });
        if (!res.ok) throw new Error(await res.text());
        return res.json();
    },
    async del(path) {
        const res = await fetch(`/api${path}`, { method: 'DELETE' });
        if (!res.ok) throw new Error(await res.text());
        return res.json();
    },
};

// ==================== 初始化 ====================
document.addEventListener('DOMContentLoaded', () => {
    loadFolders();
    loadVideos();
    setupKeyboard();
});

// ==================== 视图切换 ====================
function switchView(view) {
    state.currentView = view;
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));

    document.getElementById(`view-${view}`).classList.add('active');
    document.querySelector(`[data-view="${view}"]`).classList.add('active');

    if (view === 'videos') loadVideos();
    else if (view === 'stats') refreshStats();
    else if (view === 'records') refreshRecords();
}

// ==================== Toast 通知 ====================
function toast(msg, type = 'info') {
    const container = document.getElementById('toast-container');
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3000);
}

// ==================== 格式化工具 ====================
function fmtDuration(sec) {
    if (!sec || sec <= 0) return '00:00';
    sec = Math.floor(sec);
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h > 0) return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function fmtSize(bytes) {
    if (!bytes) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
    if (bytes < 1073741824) return `${(bytes / 1048576).toFixed(1)} MB`;
    return `${(bytes / 1073741824).toFixed(2)} GB`;
}

function fmtDate(dateStr) {
    if (!dateStr) return '从未打开';
    return dateStr.slice(0, 16);
}

// ==================== 文件夹管理 ====================
async function loadFolders() {
    try {
        const folders = await api.get('/folders');
        const list = document.getElementById('folder-list');
        if (!folders.length) {
            list.innerHTML = '<div class="empty-hint">暂无文件夹，点击 + 添加</div>';
            return;
        }

        list.innerHTML = folders.map(f => {
            const name = f.alias || f.path.split(/[/\\]/).pop();
            const watched = f.watched_videos || 0;
            const total = f.total_videos || 0;
            return `
                <div class="folder-item ${state.currentFolderId === f.id ? 'active' : ''}"
                     onclick="selectFolder(${f.id})" title="${f.path}">
                    <span class="folder-icon">📁</span>
                    <span class="folder-name">${escapeHtml(name)}</span>
                    <span class="folder-count">${watched}/${total}</span>
                </div>`;
        }).join('');

        updateFolderCounts(folders);
    } catch (e) {
        console.error('Load folders error:', e);
    }
}

function selectFolder(id) {
    state.currentFolderId = (state.currentFolderId === id) ? null : id;
    loadVideos();
    loadFolders();
}

function updateFolderCounts(folders) {
    const badge = document.getElementById('badge-total');
    let total = 0, watched = 0;
    folders.forEach(f => { total += f.total_videos || 0; watched += f.watched_videos || 0; });
    badge.textContent = total;
    document.getElementById('status-text').textContent =
        `共 ${total} 个视频 | 已看完 ${watched} 个`;
}

async function addFolder() {
    // 由于浏览器安全限制，不能直接打开文件夹选择对话框
    // 使用 prompt 输入路径
    const path = prompt('请输入视频文件夹的完整路径：\n\n例如：D:\\网课视频\\Python教程');
    if (!path || !path.trim()) return;

    try {
        const result = await api.post('/folders', { path: path.trim() });
        if (result.error) {
            toast(result.error, 'error');
            return;
        }
        toast('文件夹已添加，正在扫描...', 'info');
        await api.post(`/folders/${result.id}/scan`);
        await new Promise(r => setTimeout(r, 2000)); // 等待扫描
        await loadFolders();
        await loadVideos();
        toast('扫描完成！', 'success');
    } catch (e) {
        toast('操作失败：' + e.message, 'error');
    }
}

async function scanFolder() {
    const fid = state.currentFolderId;
    if (!fid) {
        toast('请先在左侧选择一个文件夹', 'warning');
        return;
    }
    toast('正在扫描文件夹...', 'info');
    try {
        await api.post(`/folders/${fid}/scan`);
        await new Promise(r => setTimeout(r, 2000));
        await loadFolders();
        await loadVideos();
        toast('扫描完成！', 'success');
    } catch (e) {
        toast('扫描失败：' + e.message, 'error');
    }
}

async function removeFolder() {
    const fid = state.currentFolderId;
    if (!fid) {
        toast('请先在左侧选择一个文件夹', 'warning');
        return;
    }
    if (!confirm('确定要删除此文件夹及其所有视频记录吗？（不会删除视频文件）')) return;
    try {
        await api.del(`/folders/${fid}`);
        state.currentFolderId = null;
        await loadFolders();
        await loadVideos();
        toast('文件夹已删除', 'success');
    } catch (e) {
        toast('删除失败：' + e.message, 'error');
    }
}

// 右键文件夹
document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('folder-list').addEventListener('contextmenu', (e) => {
        const item = e.target.closest('.folder-item');
        if (!item) return;
        e.preventDefault();
        // 简单操作：右键删除
        if (confirm('操作此文件夹：\n确定 = 删除\n取消 = 返回')) {
            removeFolder();
        }
    });
});

// ==================== 视频列表 ====================
async function loadVideos() {
    const params = new URLSearchParams();
    if (state.currentFolderId) params.set('folder_id', state.currentFolderId);
    if (state.filterStatus && state.filterStatus !== 'all') params.set('status', state.filterStatus);
    if (state.searchText) params.set('search', state.searchText);
    params.set('sort_by', state.sortBy);
    params.set('sort_desc', state.sortDesc);

    try {
        const videos = await api.get(`/videos?${params}`);
        renderVideoTable(videos);
        document.getElementById('video-count').textContent = `${videos.length} 个`;
    } catch (e) {
        console.error('Load videos error:', e);
    }
}

function renderVideoTable(videos) {
    const tbody = document.getElementById('video-tbody');
    if (!videos.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="empty-row">暂无视频，请添加文件夹并扫描</td></tr>';
        return;
    }

    tbody.innerHTML = videos.map(v => {
        const dur = fmtDuration(v.duration_seconds);
        const watched = fmtDuration(v.total_watch_time);
        const pct = v.duration_seconds > 0
            ? Math.min(v.total_watch_time / v.duration_seconds * 100, 100) : 0;

        let rowClass = '', statusHtml = '', fillClass = '';
        if (v.is_watched) {
            rowClass = 'row-watched';
            statusHtml = '<span class="status-badge watched">✅ 已看完</span>';
            fillClass = 'complete';
        } else if (v.total_watch_time > 0) {
            rowClass = 'row-progress';
            statusHtml = '<span class="status-badge progress">📖 学习中</span>';
            fillClass = 'watching';
        } else {
            statusHtml = '<span class="status-badge unwatched">📕 未开始</span>';
            fillClass = 'none';
        }

        const progressHtml = `
            <div class="progress-bar-wrap">
                <div class="progress-bar">
                    <div class="progress-fill ${fillClass}" style="width:${pct}%"></div>
                </div>
                <span class="progress-pct">${pct.toFixed(0)}%</span>
            </div>`;

        return `
            <tr class="${rowClass}" data-video-id="${v.id}">
                <td title="${escapeHtml(v.file_path)}">
                    <strong>${escapeHtml(v.file_name)}</strong>
                </td>
                <td class="col-dur">${dur}</td>
                <td class="col-prog">${progressHtml}</td>
                <td class="col-status">${statusHtml}</td>
                <td class="col-watch">${watched}</td>
                <td class="col-date">${fmtDate(v.last_opened)}</td>
                <td class="col-actions">
                    <div class="action-btns">
                        <button class="action-btn" title="开始学习" onclick="startStudy(${v.id})">▶</button>
                        <button class="action-btn" title="打开视频" onclick="openVideo(${v.id})">📂</button>
                        <button class="action-btn" title="打开文件夹" onclick="openFileLocation(${v.id})">📁</button>
                        ${!v.is_watched ? `<button class="action-btn" title="标为已看" onclick="markVideo(${v.id}, true)">✅</button>` : ''}
                        <button class="action-btn" title="重置" onclick="resetVideo(${v.id})">🔄</button>
                    </div>
                </td>
            </tr>`;
    }).join('');
}

function setFilter(filter, btn) {
    state.filterStatus = filter;
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    loadVideos();
}

function setSort(column) {
    if (state.sortBy === column) {
        state.sortDesc = !state.sortDesc;
    } else {
        state.sortBy = column;
        state.sortDesc = false;
    }
    loadVideos();
}

function onSearch() {
    state.searchText = document.getElementById('search-input').value;
    loadVideos();
}

// ==================== 视频操作 ====================
async function openVideo(id) {
    try {
        const video = await api.get(`/videos/${id}`);
        await api.post('/open-file', { path: video.file_path });
        await api.post('/record-open', { video_id: id });
        loadVideos();
    } catch (e) {
        toast('打开失败：' + e.message, 'error');
    }
}

async function openFileLocation(id) {
    try {
        const video = await api.get(`/videos/${id}`);
        const folder = video.file_path.replace(/[/\\][^/\\]+$/, '');
        await api.post('/open-folder', { path: folder });
    } catch (e) {
        toast('打开失败：' + e.message, 'error');
    }
}

async function markVideo(id, watched) {
    try {
        await api.put(`/videos/${id}/mark`, { watched });
        loadVideos();
        loadFolders();
        toast(watched ? '已标记为已看完' : '已标记为未看', 'success');
    } catch (e) {
        toast('操作失败：' + e.message, 'error');
    }
}

async function resetVideo(id) {
    if (!confirm('确定要重置此视频的学习进度吗？')) return;
    try {
        await api.put(`/videos/${id}/reset`);
        loadVideos();
        loadFolders();
        toast('进度已重置', 'success');
    } catch (e) {
        toast('操作失败：' + e.message, 'error');
    }
}

async function batchMark(watched) {
    const action = watched ? '标为已看' : '标为未看';
    if (!confirm(`确定将当前列表中的视频全部${action}吗？`)) return;

    try {
        const result = await api.put('/batch-mark', {
            folder_id: state.currentFolderId,
            status_filter: state.filterStatus,
            watched: watched,
            video_ids: []
        });
        loadVideos();
        loadFolders();
        toast(`已${action}：${result.count} 个视频`, 'success');
    } catch (e) {
        toast('操作失败：' + e.message, 'error');
    }
}

// ==================== 学习计时器 ====================
async function startStudy(id) {
    try {
        const video = await api.get(`/videos/${id}`);

        // 打开视频文件
        await api.post('/open-file', { path: video.file_path });

        // 设置计时器
        state.timer.videoId = id;
        state.timer.videoName = video.file_name;
        state.timer.seconds = 0;
        state.timer.paused = false;
        state.timer.running = true;
        state.timer.startTime = new Date().toISOString();

        // 显示弹窗
        document.getElementById('timer-video-name').textContent = video.file_name;
        document.getElementById('timer-display').textContent = '00:00:00';
        document.getElementById('btn-pause').textContent = '⏸ 暂停';
        document.getElementById('timer-info').textContent =
            `视频总时长：${fmtDuration(video.duration_seconds)} | 已看：${fmtDuration(video.total_watch_time)}`;

        document.getElementById('timer-modal').classList.add('show');

        // 启动计时
        state.timer.intervalId = setInterval(tickTimer, 1000);

        toast(`开始学习：${video.file_name}`, 'info');
    } catch (e) {
        toast('操作失败：' + e.message, 'error');
    }
}

function tickTimer() {
    if (!state.timer.running || state.timer.paused) return;
    state.timer.seconds++;
    document.getElementById('timer-display').textContent = fmtDuration(state.timer.seconds);
}

function togglePause() {
    state.timer.paused = !state.timer.paused;
    const btn = document.getElementById('btn-pause');
    if (state.timer.paused) {
        btn.textContent = '▶ 继续';
        btn.className = 'btn btn-success';
    } else {
        btn.textContent = '⏸ 暂停';
        btn.className = 'btn btn-warning';
    }
}

async function stopTimer() {
    if (!state.timer.running) return;

    const sec = state.timer.seconds;
    state.timer.running = false;
    clearInterval(state.timer.intervalId);

    document.getElementById('timer-modal').classList.remove('show');

    if (sec > 5 && state.timer.videoId) {
        try {
            const result = await api.post('/record-watch', {
                video_id: state.timer.videoId,
                watch_seconds: sec,
                start_time: state.timer.startTime,
                end_time: new Date().toISOString(),
            });

            const msg = `本次学习：${fmtDuration(sec)}`;
            if (result.is_now_watched) {
                toast(msg + ' 🎉 已达成50%，标记为已看完！', 'success');
            } else {
                toast(msg, 'info');
            }

            loadVideos();
            loadFolders();
        } catch (e) {
            toast('记录失败：' + e.message, 'error');
        }
    } else if (sec <= 5) {
        toast('学习时间太短，未记录', 'warning');
    }

    // 重置计时器
    state.timer.videoId = null;
    state.timer.videoName = '';
    state.timer.seconds = 0;
}

// ==================== 统计 ====================
async function refreshStats() {
    try {
        const stats = await api.get('/statistics');
        const daily = await api.get('/statistics/daily?days=30');
        renderStatCards(stats);
        drawDailyChart(daily);
        renderPeakHours(stats.peak_hours);
    } catch (e) {
        console.error('Stats error:', e);
    }
}

function renderStatCards(stats) {
    const grid = document.getElementById('stats-grid');
    const cards = [
        { icon: '📺', label: '视频总数', value: stats.total_videos, sub: `已看完 ${stats.watched_videos} 个` },
        { icon: '✅', label: '完成率', value: `${stats.completion_rate}%`, sub: `${stats.watched_videos} / ${stats.total_videos}` },
        { icon: '⏱', label: '视频总时长', value: fmtDuration(stats.total_duration), sub: `已观看 ${fmtDuration(stats.total_watch_time)}` },
        { icon: '📝', label: '学习记录', value: stats.total_records, sub: `学习 ${stats.study_days} 天 | 连续 ${stats.streak} 天` },
        { icon: '🔥', label: '今日学习', value: fmtDuration(stats.today_time), sub: `本周累计 ${fmtDuration(stats.week_time)}` },
        { icon: '🎯', label: '已开始视频', value: stats.videos_started, sub: `共 ${stats.total_videos} 个视频` },
    ];

    grid.innerHTML = cards.map(c => `
        <div class="stat-card">
            <span class="stat-icon">${c.icon}</span>
            <span class="stat-label">${c.label}</span>
            <span class="stat-value">${c.value}</span>
            <span class="stat-sub">${c.sub}</span>
        </div>
    `).join('');
}

function drawDailyChart(daily) {
    const canvas = document.getElementById('daily-chart');
    const ctx = canvas.getContext('2d');

    const W = canvas.parentElement.clientWidth - 40;
    const H = 260;
    canvas.width = W;
    canvas.height = H;

    ctx.clearRect(0, 0, W, H);

    if (!daily.length) {
        ctx.fillStyle = '#94a3b8';
        ctx.font = '14px "Microsoft YaHei UI", sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('暂无学习记录', W / 2, H / 2);
        return;
    }

    const margin = { top: 24, right: 24, bottom: 44, left: 50 };
    const pw = W - margin.left - margin.right;
    const ph = H - margin.top - margin.bottom;

    const maxSec = Math.max(...daily.map(d => d.total_sec), 1);
    const n = daily.length;
    const barW = Math.max(Math.min(pw / n * 0.7, 28), 3);
    const gap = pw / n;

    // Y轴
    ctx.strokeStyle = '#e2e8f0';
    ctx.fillStyle = '#94a3b8';
    ctx.font = '10px "Consolas", monospace';
    ctx.textAlign = 'right';
    for (let i = 0; i <= 4; i++) {
        const y = margin.top + ph - (ph * i / 4);
        ctx.beginPath();
        ctx.moveTo(margin.left, y);
        ctx.lineTo(W - margin.right, y);
        ctx.stroke();
        ctx.fillText(fmtDuration(maxSec * i / 4), margin.left - 6, y + 4);
    }

    // 柱状图
    daily.forEach((d, i) => {
        const x = margin.left + gap * i + (gap - barW) / 2;
        const barH = (d.total_sec / maxSec) * ph;
        const y = margin.top + ph - barH;

        // 渐变
        const grad = ctx.createLinearGradient(x, y, x, margin.top + ph);
        grad.addColorStop(0, '#818cf8');
        grad.addColorStop(1, '#6366f1');
        ctx.fillStyle = d.total_sec > 0 ? grad : '#e2e8f0';
        ctx.beginPath();
        ctx.roundRect(x, y, barW, barH, [3, 3, 0, 0]);
        ctx.fill();

        // 日期标签
        if (i % 7 === 0 || i === n - 1) {
            ctx.fillStyle = '#64748b';
            ctx.font = '10px "Microsoft YaHei UI", sans-serif';
            ctx.textAlign = 'center';
            ctx.fillText(d.day.slice(5), x + barW / 2, margin.top + ph + 16);
        }
    });
}

function renderPeakHours(peakHours) {
    const container = document.getElementById('peak-chart');
    if (!peakHours || !peakHours.length) {
        container.innerHTML = '<div style="padding:16px;color:#94a3b8;text-align:center">暂无数据</div>';
        return;
    }

    const maxCount = peakHours[0][1];
    container.innerHTML = peakHours.slice(0, 6).map(([h, cnt]) => `
        <div class="peak-row">
            <span class="peak-label">${h}:00 - ${h + 1}:00</span>
            <div class="peak-bar-wrap">
                <div class="peak-bar" style="width:${(cnt / maxCount * 100).toFixed(0)}%"></div>
            </div>
            <span class="peak-count">${cnt} 次</span>
        </div>
    `).join('');
}

// ==================== 学习记录 ====================
function initRecordDates() {
    const now = new Date();
    const weekAgo = new Date(now - 7 * 86400000);
    document.getElementById('rec-from').value = weekAgo.toISOString().slice(0, 10);
    document.getElementById('rec-to').value = now.toISOString().slice(0, 10);
}

async function refreshRecords() {
    const from = document.getElementById('rec-from').value;
    const to = document.getElementById('rec-to').value;
    try {
        const records = await api.get(`/records?from=${from}&to=${to}&limit=1000`);
        renderRecords(records);
    } catch (e) {
        console.error('Records error:', e);
    }
}

function renderRecords(records) {
    const tbody = document.getElementById('record-tbody');
    if (!records.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-row">暂无记录</td></tr>';
        document.getElementById('records-summary').textContent = '';
        return;
    }

    let totalSec = 0;
    tbody.innerHTML = records.map(r => {
        totalSec += r.duration_seconds || 0;
        return `
            <tr>
                <td>${(r.start_time || '').slice(0, 10)}</td>
                <td>${escapeHtml(r.file_name || '已删除')}</td>
                <td class="col-dur">${fmtDuration(r.duration_seconds)}</td>
                <td>${r.start_time || '-'}</td>
                <td>${r.end_time || '-'}</td>
            </tr>`;
    }).join('');

    document.getElementById('records-summary').textContent =
        `共 ${records.length} 条记录 | 总学习时长：${fmtDuration(totalSec)}`;
}

async function exportCSV() {
    const from = document.getElementById('rec-from').value;
    const to = document.getElementById('rec-to').value;
    try {
        const records = await api.get(`/records?from=${from}&to=${to}&limit=10000`);
        if (!records.length) {
            toast('没有可导出的记录', 'warning');
            return;
        }

        let csv = '﻿日期,视频名称,学习时长(秒),开始时间,结束时间\n';
        records.forEach(r => {
            csv += `${(r.start_time || '').slice(0, 10)},${r.file_name || '已删除'},${r.duration_seconds},${r.start_time || ''},${r.end_time || ''}\n`;
        });

        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `学习记录_${from}_${to}.csv`;
        a.click();
        URL.revokeObjectURL(url);
        toast(`已导出 ${records.length} 条记录`, 'success');
    } catch (e) {
        toast('导出失败：' + e.message, 'error');
    }
}

// ==================== 工具 ====================
function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function setupKeyboard() {
    document.addEventListener('keydown', (e) => {
        // Ctrl+F 聚焦搜索
        if (e.ctrlKey && e.key === 'f') {
            e.preventDefault();
            document.getElementById('search-input')?.focus();
        }
        // Escape 关闭计时器
        if (e.key === 'Escape' && state.timer.running && !state.timer.paused) {
            togglePause();
        }
    });

    // 初始化记录日期
    initRecordDates();
}
