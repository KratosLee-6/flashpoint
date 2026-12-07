//! M3-1 工程验证样例：Tauri v2 + SQLite（rusqlite bundled）。
//!
//! 验收口径（34 号文 M3-1）：断网启动、写入、重启数据仍在。
//! 两种运行模式：
//!   正常启动    —— 打开窗口，显示持久化的启动次数，可点按钮追加；
//!   --headless-check —— 无窗口：写一行 → 读回 → 打印 JSON → 退出（CI 可跑）。
//!
//! 数据库落在系统 app_data_dir（不让样例污染仓库）。

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use rusqlite::Connection;
use std::path::PathBuf;
use tauri::Manager;

fn db_path(app: &tauri::AppHandle) -> PathBuf {
    let dir = app.path().app_data_dir().expect("app_data_dir");
    std::fs::create_dir_all(&dir).expect("create data dir");
    dir.join("sample.db")
}

fn open_db(path: &PathBuf) -> Connection {
    let conn = Connection::open(path).expect("open sqlite");
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS launches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL DEFAULT (datetime('now'))
        );",
    )
    .expect("migrate");
    conn
}

fn record_launch(path: &PathBuf) -> i64 {
    let conn = open_db(path);
    conn.execute("INSERT INTO launches DEFAULT VALUES;", []).expect("insert");
    conn.query_row("SELECT COUNT(*) FROM launches;", [], |row| row.get(0))
        .expect("count")
}

fn read_count(path: &PathBuf) -> i64 {
    let conn = open_db(path);
    conn.query_row("SELECT COUNT(*) FROM launches;", [], |row| row.get(0))
        .expect("count")
}

#[tauri::command]
fn hits(app: tauri::AppHandle) -> i64 {
    record_launch(&db_path(&app))
}

#[tauri::command]
fn count(app: tauri::AppHandle) -> i64 {
    read_count(&db_path(&app))
}

fn headless_check() {
    // 与窗口模式同一套持久化逻辑，但数据放临时目录（幂等可重复跑）。
    let dir = std::env::temp_dir().join("shell-sample-headless");
    std::fs::create_dir_all(&dir).expect("mkdir");
    let path = dir.join("sample.db");
    let first = read_count(&path);
    let after = record_launch(&path);
    assert!(after == first + 1, "写入后计数必须 +1");
    let reread = read_count(&path);
    assert!(reread == after, "重读必须一致");
    println!(
        "{}",
        json_result(&[
            ("check", "sqlite_rw_ok"),
            ("before", &first.to_string()),
            ("after", &after.to_string()),
            ("db", &path.to_string_lossy()),
        ])
    );
}

fn json_result(pairs: &[(&str, &str)]) -> String {
    let body: Vec<String> = pairs
        .iter()
        .map(|(k, v)| format!("\"{k}\":\"{v}\""))
        .collect();
    format!("{{{}}}", body.join(","))
}

fn main() {
    if std::env::args().any(|a| a == "--headless-check") {
        headless_check();
        return;
    }
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![hits, count])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
