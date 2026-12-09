import asyncio
import inspect
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import flet as ft

STUDY_SECONDS = 30 * 60
REST_SECONDS = 10 * 60

DATA_DIR = ""
DB_PATH = ""
FILES_DIR = ""


def db_execute(sql, params=()):
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def db_query(sql, params=()):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def human_size(num):
    num = int(num or 0)
    if num < 1024:
        return f"{num} B"
    num = num / 1024
    if num < 1024:
        return f"{num:.1f} KB"
    num = num / 1024
    if num < 1024:
        return f"{num:.1f} MB"
    return f"{num / 1024:.1f} GB"


def main(page: ft.Page):
    page.title = "日常助手"
    try:
        page.window.icon = "assets/icon.png"
    except Exception:
        pass
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = "#F2F4F7"
    page.padding = 0

    def snack(message):
        try:
            page.open(ft.SnackBar(ft.Text(message)))
        except Exception:
            pass

    file_picker = ft.FilePicker()
    try:
        page.services.append(file_picker)
    except Exception:
        try:
            page.overlay.append(file_picker)
        except Exception:
            pass

    app_state = {"ready": False}
    data_status = ft.Text("数据初始化中...", size=11, color="grey")

    async def init_storage():
        global DATA_DIR, DB_PATH, FILES_DIR
        DATA_DIR = await ft.get_application_documents_directory()
        DB_PATH = os.path.join(DATA_DIR, "daily_assistant.db")
        FILES_DIR = os.path.join(DATA_DIR, "files")
        os.makedirs(FILES_DIR, exist_ok=True)

        db_execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                event_date TEXT NOT NULL,
                note TEXT DEFAULT '',
                done INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db_execute("""
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                path TEXT NOT NULL,
                size INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def refresh_events():
        if not app_state["ready"]:
            return
        rows = db_query("SELECT * FROM events ORDER BY done ASC, event_date ASC, id DESC")
        event_list.controls.clear()

        if not rows:
            event_list.controls.append(
                ft.Container(
                    content=ft.Text("还没有事件，先添加一个。", color="grey"),
                    padding=20,
                )
            )
        for row in rows:
            done = bool(row["done"])
            title = ("✓ " if done else "") + row["title"]
            detail = row["event_date"]
            if row["note"]:
                detail += " · " + row["note"][:30]

            event_list.controls.append(
                ft.Container(
                    bgcolor="white",
                    border_radius=15,
                    padding=12,
                    margin=10,
                    content=ft.Row([
                        ft.Checkbox(
                            value=done,
                            on_change=lambda e, i=row["id"]: set_event_done(i, e.control.value),
                        ),
                        ft.Column([
                            ft.Text(title, size=16, weight="bold"),
                            ft.Text(detail, size=12, color="grey"),
                        ], spacing=2, expand=True),
                        ft.IconButton(
                            icon=ft.Icons.DELETE_OUTLINE,
                            icon_color="grey",
                            tooltip="删除",
                            on_click=lambda e, i=row["id"]: delete_event(i),
                        ),
                    ])
                )
            )
        page.update()

    def add_event(e):
        if not app_state["ready"]:
            data_status.value = "数据还没准备好，请稍等"
            data_status.color = "#FF3B30"
            page.update()
            return
        title = (event_title.value or "").strip()
        date_text = (event_date.value or "").strip()
        note = (event_note.value or "").strip()

        if not title:
            snack("先写事件标题")
            return
        try:
            datetime.strptime(date_text, "%Y-%m-%d")
        except ValueError:
            snack("日期格式写成 2026-05-20")
            return

        db_execute(
            "INSERT INTO events (title, event_date, note, done) VALUES (?, ?, ?, 0)",
            (title, date_text, note),
        )
        event_title.value = ""
        event_note.value = ""
        event_feedback.value = "已添加：" + title
        event_feedback.color = "#34C759"
        refresh_events()
        snack("事件已添加")

    def set_event_done(event_id, value):
        if not app_state["ready"]:
            return
        db_execute("UPDATE events SET done = ? WHERE id = ?", (1 if value else 0, event_id))
        refresh_events()

    def delete_event(event_id):
        if not app_state["ready"]:
            return
        db_execute("DELETE FROM events WHERE id = ?", (event_id,))
        refresh_events()

    def refresh_files(query=""):
        if not app_state["ready"]:
            return
        q = (query or "").strip()
        if q:
            rows = db_query(
                "SELECT * FROM files WHERE original_name LIKE ? ORDER BY id DESC",
                (f"%{q}%",),
            )
        else:
            rows = db_query("SELECT * FROM files ORDER BY id DESC")

        file_list.controls.clear()
        if not rows:
            file_list.controls.append(
                ft.Container(
                    content=ft.Text("还没有文件，点上面导入。", color="grey"),
                    padding=20,
                )
            )
        for row in rows:
            file_list.controls.append(
                ft.Container(
                    bgcolor="white",
                    border_radius=15,
                    padding=12,
                    margin=10,
                    content=ft.Row([
                        ft.Icon(ft.Icons.INSERT_DRIVE_FILE, color="#FF3B30"),
                        ft.Column([
                            ft.Text(row["original_name"], size=15, weight="bold"),
                            ft.Text(human_size(row["size"]), size=12, color="grey"),
                        ], spacing=2, expand=True),
                        ft.IconButton(
                            icon=ft.Icons.OPEN_IN_NEW,
                            icon_color="#FF3B30",
                            tooltip="打开",
                            on_click=lambda e, p=row["path"]: page.run_task(open_file, p),
                        ),
                        ft.IconButton(
                            icon=ft.Icons.DELETE_OUTLINE,
                            icon_color="grey",
                            tooltip="删除",
                            on_click=lambda e, i=row["id"], p=row["path"]: delete_file(i, p),
                        ),
                    ])
                )
            )
        page.update()

    async def open_file(path):
        try:
            uri = Path(path).as_uri()
            result = page.launch_url(uri)
            if inspect.isawaitable(result):
                await result
        except Exception:
            snack("无法直接打开，文件保存在：" + path)

    def delete_file(file_id, path):
        if not app_state["ready"]:
            return
        db_execute("DELETE FROM files WHERE id = ?", (file_id,))
        try:
            abs_path = os.path.abspath(path)
            files_root = os.path.abspath(FILES_DIR) + os.sep
            if abs_path.startswith(files_root) and os.path.exists(abs_path):
                os.remove(abs_path)
        except Exception:
            pass
        refresh_files(file_search.value)
        snack("文件已删除")

    async def import_picked_files(files):
        if not app_state["ready"]:
            snack("数据正在初始化，请稍等")
            return
        if not FILES_DIR:
            snack("数据目录还没准备好，稍后再试")
            return
        result = files or []
        if not isinstance(result, list):
            result = list(result)

        count = 0
        for f in result:
            name = getattr(f, "name", None) or "未命名文件"
            src_path = getattr(f, "path", None)
            data = getattr(f, "bytes", None)
            ext = os.path.splitext(name)[1]
            stored_name = uuid.uuid4().hex + ext
            dest = os.path.join(FILES_DIR, stored_name)

            try:
                if src_path and os.path.exists(src_path):
                    shutil.copy2(src_path, dest)
                elif data:
                    with open(dest, "wb") as out:
                        out.write(data)
                else:
                    continue

                size = os.path.getsize(dest)
                db_execute(
                    "INSERT INTO files (original_name, stored_name, path, size) VALUES (?, ?, ?, ?)",
                    (name, stored_name, dest, size),
                )
                count += 1
            except Exception:
                snack("导入失败：" + name)

        if count:
            refresh_files(file_search.value)
            snack(f"已导入 {count} 个文件")

    def on_file_picker_result(e):
        if getattr(e, "files", None):
            page.run_task(import_picked_files, e.files)

    file_picker.on_result = on_file_picker_result

    async def handle_picker_awaitable(awaitable):
        try:
            result = await awaitable
            if result:
                await import_picked_files(result)
        except Exception as ex:
            snack("选择文件失败：" + str(ex))

    timer_text = ft.Text("30:00", size=72, weight="bold", color="#1A1A1A")
    status_text = ft.Text("准备学习", size=30, weight="bold", color="#FF3B30")
    timer_state = {
        "mode": "study",
        "remaining": STUDY_SECONDS,
        "running": False,
        "end_time": None,
    }

    def format_time(seconds):
        m, s = divmod(max(0, int(seconds)), 60)
        return f"{m:02d}:{s:02d}"

    def apply_timer_ui():
        if timer_state["mode"] == "study":
            status_text.value = "专注学习"
            status_text.color = "#FF3B30"
            btn_switch.text = "切到休息"
        else:
            status_text.value = "休息一下"
            status_text.color = "#34C759"
            btn_switch.text = "切到学习"
        timer_text.value = format_time(timer_state["remaining"])
        page.update()

    async def timer_loop():
        while True:
            await asyncio.sleep(1)
            if not timer_state["running"] or timer_state["end_time"] is None:
                continue

            remaining = max(
                0,
                int((timer_state["end_time"] - datetime.now()).total_seconds()),
            )
            timer_state["remaining"] = remaining
            timer_text.value = format_time(remaining)
            page.update()

            if remaining <= 0:
                if timer_state["mode"] == "study":
                    timer_state["mode"] = "rest"
                    timer_state["remaining"] = REST_SECONDS
                else:
                    timer_state["mode"] = "study"
                    timer_state["remaining"] = STUDY_SECONDS
                timer_state["end_time"] = datetime.now() + timedelta(
                    seconds=timer_state["remaining"]
                )
                apply_timer_ui()

    def toggle_timer(e):
        if timer_state["running"]:
            remaining = max(
                0,
                int((timer_state["end_time"] - datetime.now()).total_seconds()),
            )
            timer_state["remaining"] = remaining
            timer_state["running"] = False
            timer_state["end_time"] = None
            btn_timer.text = "开始"
        else:
            timer_state["end_time"] = datetime.now() + timedelta(
                seconds=timer_state["remaining"]
            )
            timer_state["running"] = True
            btn_timer.text = "暂停"
        apply_timer_ui()

    def switch_mode(e):
        timer_state["running"] = False
        timer_state["end_time"] = None
        if timer_state["mode"] == "study":
            timer_state["mode"] = "rest"
            timer_state["remaining"] = REST_SECONDS
        else:
            timer_state["mode"] = "study"
            timer_state["remaining"] = STUDY_SECONDS
        btn_timer.text = "开始"
        apply_timer_ui()

    event_feedback = ft.Text("", size=12, color="#34C759")
    event_title = ft.TextField(
        label="事件标题",
        hint_text="例如：交实验报告",
    )
    event_date = ft.TextField(
        label="日期",
        value=datetime.now().strftime("%Y-%m-%d"),
        hint_text="YYYY-MM-DD",
    )
    event_note = ft.TextField(
        label="备注（可选）",
        multiline=True,
        min_lines=1,
        max_lines=3,
    )
    event_list = ft.ListView(expand=True, spacing=0, padding=10)

    view_events = ft.Column([
        ft.Container(
            content=ft.Text("事件", size=30, weight="bold"),
            padding=20,
        ),
        ft.Container(
            bgcolor="white",
            border_radius=15,
            padding=15,
            margin=15,
            content=ft.Column([
                event_title,
                event_date,
                event_note,
                ft.FilledButton(
                    "添加事件",
                    on_click=add_event,
                    style=ft.ButtonStyle(
                        bgcolor="#FF3B30",
                        color="white",
                        shape=ft.RoundedRectangleBorder(radius=12),
                    ),
                ),
                event_feedback,
            ], spacing=10),
        ),
        event_list,
    ], expand=True)

    file_search = ft.TextField(
        label="搜索文件",
        prefix_icon=ft.Icons.SEARCH,
        on_change=lambda e: refresh_files(e.control.value),
    )
    file_list = ft.ListView(expand=True, spacing=0, padding=10)

    def on_import_click(e):
        if not app_state["ready"]:
            data_status.value = "数据还没准备好，请稍等"
            data_status.color = "#FF3B30"
            page.update()
            return
        try:
            result = file_picker.pick_files(allow_multiple=True)
            if inspect.isawaitable(result):
                page.run_task(handle_picker_awaitable, result)
            elif result:
                page.run_task(import_picked_files, result)
        except Exception as ex:
            snack("选择文件失败：" + str(ex))

    view_files = ft.Column([
        ft.Container(
            content=ft.Text("文件", size=30, weight="bold"),
            padding=20,
        ),
        ft.Container(
            bgcolor="white",
            border_radius=15,
            padding=15,
            margin=15,
            content=ft.Column([
                file_search,
                ft.FilledButton(
                    "导入文件",
                    icon=ft.Icons.UPLOAD_FILE,
                    on_click=on_import_click,
                    style=ft.ButtonStyle(
                        bgcolor="#FF3B30",
                        color="white",
                        shape=ft.RoundedRectangleBorder(radius=12),
                    ),
                ),
                ft.Text(
                    "文件会复制到 App 的资料库，原文件不会被移动。",
                    size=11,
                    color="grey",
                ),
            ], spacing=10),
        ),
        file_list,
    ], expand=True)

    btn_timer = ft.FilledButton(
        "开始",
        on_click=toggle_timer,
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=25),
            bgcolor="#FF3B30",
            color="white",
        ),
    )
    btn_switch = ft.OutlinedButton(
        "切到休息",
        on_click=switch_mode,
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=25),
            color="#FF3B30",
        ),
    )

    view_study = ft.Column([
        ft.Container(
            content=ft.Text("学习循环", size=30, weight="bold"),
            padding=20,
        ),
        ft.Container(
            content=ft.Column([
                status_text,
                timer_text,
                ft.Container(height=20),
                ft.Row(
                    [btn_timer, btn_switch],
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=12,
                    wrap=True,
                ),
                ft.Container(height=10),
                ft.Text(
                    "学习 30 分钟 / 休息 10 分钟",
                    size=12,
                    color="grey",
                ),
                ft.Text(
                    "计时按结束时间计算，切后台再回来会比原来准。",
                    size=11,
                    color="grey",
                ),
            ], alignment="center", horizontal_alignment="center"),
            expand=True,
        ),
    ], expand=True)

    main_container = ft.Container(content=view_events, expand=True)

    def switch_tab(e):
        idx = e.control.selected_index
        if idx == 0:
            main_container.content = view_events
        elif idx == 1:
            main_container.content = view_files
        elif idx == 2:
            main_container.content = view_study
        page.update()

    nav_bar = ft.NavigationBar(
        selected_index=0,
        on_change=switch_tab,
        bgcolor="white",
        indicator_color="#FFE5E5",
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.CHECK_CIRCLE_OUTLINE, label="事件"),
            ft.NavigationBarDestination(icon=ft.Icons.FOLDER_OUTLINED, label="文件"),
            ft.NavigationBarDestination(icon=ft.Icons.BOOK, label="学习"),
        ],
    )

    async def init_app():
        try:
            await init_storage()
            app_state["ready"] = True
            data_status.value = "数据已就绪"
            data_status.color = "#34C759"
            refresh_events()
            refresh_files()
        except Exception as ex:
            data_status.value = "初始化失败：" + str(ex)
            data_status.color = "#FF3B30"
            page.update()
            snack("初始化失败：" + str(ex))

    page.add(ft.Column([data_status, main_container], expand=True), nav_bar)
    page.run_task(init_app)
    page.run_task(timer_loop)


ft.run(main)
