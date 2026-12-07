//! 闪光点桌面壳 —— Tauri v2 + SQLite + 融合 sidecar 自动拉起。
//!
//! sidecar (flashpoint-fusion) 声明在 tauri.conf.json externalBin 中，
//! 通过 tauri-plugin-shell 的 sidecar API 启动（Tauri 自动处理目标三元组和路径）。
//! 启动时检测 4199 端口：sidecar 已在跑则复用；否则拉起。

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod migrate;
mod store;

use rusqlite::Connection;
use std::path::PathBuf;
use std::sync::Mutex;
use tauri::Manager;
use tauri_plugin_shell::ShellExt;

pub const FUSION_PORT: u16 = 4199;

fn db_path(app: &tauri::AppHandle) -> PathBuf {
    let dir = app.path().app_data_dir().expect("app_data_dir");
    std::fs::create_dir_all(&dir).expect("create data dir");
    dir.join("shell.db")
}

fn open_db(path: &PathBuf) -> Connection {
    let conn = Connection::open(path).expect("open sqlite");
    migrate::ensure_schema(&conn).expect("migrate schema");
    store::ensure_schema(&conn).expect("store schema");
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

#[derive(serde::Deserialize)]
struct RecordUpsert {
    id: String,
    title: String,
    #[serde(default)]
    body: String,
    #[serde(default)]
    summary: String,
    #[serde(default = "default_kind")]
    kind: String,
    #[serde(default)]
    project: String,
    #[serde(default)]
    tags: Vec<String>,
    #[serde(default)]
    favorite: bool,
    #[serde(default)]
    score: Option<f64>,
}

fn default_kind() -> String {
    "note".into()
}

const KINDS: [&str; 5] = ["session", "document", "note", "collision", "file"];

fn now_iso() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let days = (secs / 86_400) as i64;
    let rem = secs % 86_400;
    let (h, m, s) = (rem / 3600, (rem % 3600) / 60, rem % 60);
    let z = days as i64 + 719_468;
    let era = z / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if month <= 2 { y + 1 } else { y };
    format!("{year:04}-{month:02}-{d:02}T{h:02}:{m:02}:{s:02}Z")
}

#[tauri::command]
fn upsert_record(app: tauri::AppHandle, record: RecordUpsert) -> Result<String, String> {
    let title = record.title.trim().to_string();
    if title.is_empty() || title.len() > 300 {
        return Err("标题不能为空且不超过 300 字符".into());
    }
    if record.id.is_empty() || record.id.len() > 180 {
        return Err("编号无效".into());
    }
    if !KINDS.contains(&record.kind.as_str()) {
        return Err("资料类型不支持".into());
    }
    if let Some(score) = record.score {
        if !(0.0..=10.0).contains(&score) {
            return Err("归档分须为 0–10".into());
        }
    }
    for t in &record.tags {
        if t.is_empty() || t.len() > 180 {
            return Err("标签格式无效".into());
        }
    }
    let conn = open_db(&db_path(&app));
    let now = now_iso();
    let tags_json = serde_json::to_string(&record.tags).map_err(|e| e.to_string())?;
    conn.execute(
        "INSERT INTO records (id,title,body,summary,kind,project,source,created,updated,
         status,favorite,score,parents_json,tags_json,evidence_json)
         VALUES (?1,?2,?3,'',?4,?5,'桌面壳记录',?6,?6,'inbox',?7,?8,'[]',?9,'{}')
         ON CONFLICT(id) DO UPDATE SET
           title=excluded.title, body=excluded.body, summary=excluded.summary,
           project=excluded.project, updated=excluded.updated,
           favorite=excluded.favorite, score=excluded.score, tags_json=excluded.tags_json",
        rusqlite::params![
            record.id, title, record.body, record.summary, record.kind, record.project,
            now, record.favorite as i64, record.score, tags_json,
        ],
    )
    .map_err(|e| format!("写入失败：{e}"))?;
    Ok(record.id)
}

#[tauri::command]
fn delete_record(app: tauri::AppHandle, id: String) -> Result<(), String> {
    if id.is_empty() || id.len() > 180 {
        return Err("编号无效".into());
    }
    let conn = open_db(&db_path(&app));
    conn.execute("DELETE FROM records WHERE id = ?1;", rusqlite::params![id])
        .map_err(|e| format!("删除失败：{e}"))?;
    Ok(())
}

#[tauri::command]
fn toggle_favorite(app: tauri::AppHandle, id: String) -> Result<bool, String> {
    let conn = open_db(&db_path(&app));
    conn.execute(
        "UPDATE records SET favorite = 1 - favorite WHERE id = ?1;",
        rusqlite::params![id],
    )
    .map_err(|e| format!("更新失败：{e}"))?;
    let fav: i64 = conn
        .query_row("SELECT favorite FROM records WHERE id = ?1;", rusqlite::params![id], |row| {
            row.get(0)
        })
        .map_err(|e| format!("更新失败：{e}"))?;
    Ok(fav != 0)
}

#[derive(serde::Serialize)]
struct LibraryRow {
    id: String,
    title: String,
    summary: String,
    kind: String,
    updated: String,
    favorite: bool,
}

#[tauri::command]
fn list_records(app: tauri::AppHandle, query: String, limit: i64) -> Vec<LibraryRow> {
    let conn = open_db(&db_path(&app));
    let term = format!("%{}%", query.replace('%', "").replace('_', ""));
    let limit = if (1..=500).contains(&limit) { limit } else { 100 };
    let mut stmt = match conn.prepare(
        "SELECT id, title, summary, kind, updated, favorite FROM records
         WHERE ('' = ?1 OR title LIKE ?1 OR summary LIKE ?1)
         ORDER BY updated DESC LIMIT ?2",
    ) {
        Ok(s) => s,
        Err(_) => return vec![],
    };
    let rows = stmt.query_map(rusqlite::params![term, limit], |row| {
        Ok(LibraryRow {
            id: row.get(0)?,
            title: row.get(1)?,
            summary: row.get(2)?,
            kind: row.get(3)?,
            updated: row.get(4)?,
            favorite: row.get::<_, i64>(5)? != 0,
        })
    });
    match rows {
        Ok(iter) => iter.filter_map(|r| r.ok()).collect(),
        Err(_) => vec![],
    }
}

#[tauri::command]
fn migrate_backup(app: tauri::AppHandle, backup_text: String) -> Result<usize, String> {
    let mut conn = open_db(&db_path(&app));
    migrate::migrate_backup(&mut conn, &backup_text)
}

#[derive(serde::Serialize)]
struct MigrationMeta {
    key: String,
    value: String,
}

#[tauri::command]
fn migration_meta(app: tauri::AppHandle) -> Vec<MigrationMeta> {
    let conn = open_db(&db_path(&app));
    migrate::migration_meta(&conn)
        .into_iter()
        .map(|(key, value)| MigrationMeta { key, value })
        .collect()
}

#[tauri::command]
fn count_records(app: tauri::AppHandle) -> i64 {
    let conn = open_db(&db_path(&app));
    conn.query_row("SELECT COUNT(*) FROM records;", [], |row| row.get(0))
        .unwrap_or(0)
}

/// 融合服务端口是否可达。
#[tauri::command]
fn fusion_healthy() -> bool {
    std::net::TcpStream::connect(("127.0.0.1", FUSION_PORT)).is_ok()
}

/// sidecar API 基址。端口只在此处（`FUSION_PORT`）定义一次，
/// 前端通过 `fusion_base_url` 取得后拼接 `/api/…`，避免在 JS/CSP 里各写一份端口。
#[tauri::command]
fn fusion_base_url() -> String {
    format!("http://127.0.0.1:{FUSION_PORT}")
}

/// 读界面状态块（39 号文迁移 A1）。缺失返回 null，让界面按首次运行处理。
#[tauri::command]
fn store_get(app: tauri::AppHandle, key: String) -> Result<Option<String>, String> {
    store::get(&open_db(&db_path(&app)), &key)
}

/// 写界面状态块。整块 JSON 一次写入，键值分离，替换前快照用另一个键存。
#[tauri::command]
fn store_set(app: tauri::AppHandle, key: String, value: String) -> Result<(), String> {
    store::set(&open_db(&db_path(&app)), &key, &value)
}

struct SidecarChild(Mutex<Option<tauri_plugin_shell::process::CommandChild>>);
fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarChild(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![
            hits, count, migrate_backup, migration_meta, count_records, list_records,
            upsert_record, delete_record, toggle_favorite, fusion_healthy, fusion_base_url,
            store_get, store_set
        ])
        .setup(|app| {
            // sidecar 自动拉起：如果 4199 端口未被占，用 Tauri shell sidecar API 启动。
            // tauri-plugin-shell 的 sidecar() 方法自动解析 externalBin 路径和目标三元组。
            if std::net::TcpStream::connect(("127.0.0.1", FUSION_PORT)).is_err() {
                let sidecar = app.shell().sidecar("flashpoint-fusion");
                match sidecar {
                    Ok(cmd) => match cmd.args(["--port", &FUSION_PORT.to_string()]).spawn() {
                        Ok((_rx, child)) => {
                            // 句柄存进已注册的状态里：退出时才有办法回收（app.manage 只能在 run 之前调用）。
                            *app.state::<SidecarChild>().0.lock().unwrap() = Some(child);
                            println!("[sidecar] flashpoint-fusion started on port {FUSION_PORT}");
                        }
                        Err(e) => eprintln!("[sidecar] 启动失败：{e}"),
                    },
                    Err(e) => eprintln!("[sidecar] 解析失败：{e}"),
                }
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            // 退出回收：否则 flashpoint-fusion.exe 留在后台占住 4199，下一次启动会误判“服务已在跑”。
            if let Some(child) = handle.state::<SidecarChild>().0.lock().unwrap().take() {
                // PyInstaller onefile 先起引导进程再起真正的服务进程，只结束父进程会留下
                // 一个仍然占着端口的孤儿。Windows 下按进程树回收。
                #[cfg(target_os = "windows")]
                let _ = std::process::Command::new("taskkill")
                    .args(["/T", "/F", "/PID", &child.pid().to_string()])
                    .status();
                #[cfg(not(target_os = "windows"))]
                let _ = child.kill();
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fusion_base_url_points_at_the_declared_port() {
        assert_eq!(fusion_base_url(), format!("http://127.0.0.1:{FUSION_PORT}"));
    }
}
