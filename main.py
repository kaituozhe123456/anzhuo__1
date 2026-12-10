import os
import shutil
import sqlite3
import uuid

import flet as ft


async def main(page: ft.Page):
    page.title = "环境诊断"
    page.bgcolor = "#F2F4F7"
    page.padding = 20

    storage_paths = ft.StoragePaths()
    file_picker = ft.FilePicker()

    data_dir = ""
    files_dir = ""
    db_path = ""

    status = ft.Text("正在初始化...", size=14, color="grey")
    log = ft.Text("", size=13)

    async def init():
        nonlocal data_dir, files_dir, db_path
        try:
            data_dir = await storage_paths.get_application_documents_directory()
            files_dir = os.path.join(data_dir, "files")
            os.makedirs(files_dir, exist_ok=True)
            db_path = os.path.join(data_dir, "diagnostic.db")

            conn = sqlite3.connect(db_path)
            conn.execute(
                "CREATE TABLE IF NOT EXISTS test (id INTEGER PRIMARY KEY, value TEXT)"
            )
            conn.commit()
            conn.close()

            status.value = "目录和数据库已就绪"
            status.color = "#34C759"
        except Exception as ex:
            status.value = "初始化失败：" + repr(ex)
            status.color = "#FF3B30"
        page.update()

    def test_sqlite(e):
        try:
            conn = sqlite3.connect(db_path)
            conn.execute("INSERT INTO test (value) VALUES (?)", ("hello",))
            conn.commit()
            rows = conn.execute(
                "SELECT id, value FROM test ORDER BY id DESC LIMIT 3"
            ).fetchall()
            conn.close()

            log.value = "SQLite 正常\n" + "\n".join(str(row) for row in rows)
        except Exception as ex:
            log.value = "SQLite 失败：" + repr(ex)
        page.update()

    def on_file_result(e):
        try:
            files = e.files or []
            if not files:
                log.value = "没有选择文件"
                page.update()
                return

            f = files[0]
            name = f.name
            src = f.path
            ext = os.path.splitext(name)[1]
            dest = os.path.join(files_dir, uuid.uuid4().hex + ext)

            shutil.copy2(src, dest)
            size = os.path.getsize(dest)

            log.value = f"文件选择正常\n文件名：{name}\n复制到：{dest}\n大小：{size} bytes"
        except Exception as ex:
            log.value = "文件选择失败：" + repr(ex)
        page.update()

    file_picker.on_result = on_file_result

    def test_file_picker(e):
        file_picker.pick_files(allow_multiple=False)

    page.add(
        ft.Text("环境诊断", size=28, weight="bold"),
        status,
        ft.Container(height=10),
        ft.FilledButton("测试 SQLite", on_click=test_sqlite),
        ft.FilledButton("选择文件并复制", on_click=test_file_picker),
        ft.Container(height=10),
        ft.Text("日志：", weight="bold"),
        log,
    )
    page.update()
    page.run_task(init)


ft.run(main)
