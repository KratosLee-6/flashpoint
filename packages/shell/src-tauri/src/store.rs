//! 界面状态块的持久化键值存储（39 号文迁移 A1）。
//!
//! A1 决定：这一版 SQLite 只承担「整块状态 JSON 的耐久存储」——`app/storage.js`
//! 的 interface 语义原样保留（字符串级 CAS、替换前快照、恢复保护）。
//! 行式 `records` 表与它的 command 先原样留着，等 A2 再接。
//!
//! 与 `migrate.rs` 分开：本模块只管两个键的读写，不碰备份格式与事务迁移。

use rusqlite::Connection;

/// 与 Web 版 localStorage 容量同量级；超出即拒绝写入，不静默截断。
pub const MAX_VALUE_BYTES: usize = 8 * 1024 * 1024;

pub fn ensure_schema(conn: &Connection) -> rusqlite::Result<()> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS kv (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated TEXT NOT NULL DEFAULT (datetime('now'))
        );",
    )
}

/// 键只允许 ASCII 字母数字与 `-_.`（当前实际用到的：
/// `sparkroom-state-v1` / `sparkroom-before-restore-v1`）。
fn valid_key(key: &str) -> bool {
    !key.is_empty()
        && key.len() <= 180
        && key
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.'))
}

pub fn get(conn: &Connection, key: &str) -> Result<Option<String>, String> {
    if !valid_key(key) {
        return Err("存储键无效".into());
    }
    let mut statement = conn
        .prepare("SELECT value FROM kv WHERE key = ?1")
        .map_err(|e| format!("读取失败：{e}"))?;
    let mut rows = statement
        .query([key])
        .map_err(|e| format!("读取失败：{e}"))?;
    match rows.next().map_err(|e| format!("读取失败：{e}"))? {
        Some(row) => Ok(Some(row.get(0).map_err(|e| format!("读取失败：{e}"))?)),
        None => Ok(None),
    }
}

pub fn set(conn: &Connection, key: &str, value: &str) -> Result<(), String> {
    if !valid_key(key) {
        return Err("存储键无效".into());
    }
    if value.len() > MAX_VALUE_BYTES {
        return Err(format!(
            "资料库超过 {} MB 上限，未写入；原有资料已保留",
            MAX_VALUE_BYTES / 1024 / 1024
        ));
    }
    conn.execute(
        "INSERT INTO kv (key, value, updated) VALUES (?1, ?2, datetime('now'))
         ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated = excluded.updated;",
        rusqlite::params![key, value],
    )
    .map_err(|e| format!("写入失败：{e}"))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn conn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        ensure_schema(&conn).unwrap();
        conn
    }

    #[test]
    fn missing_key_reads_as_none_not_error() {
        assert_eq!(get(&conn(), "sparkroom-state-v1").unwrap(), None);
    }

    #[test]
    fn set_then_get_round_trips_and_overwrites() {
        let c = conn();
        set(&c, "sparkroom-state-v1", r#"{"revision":1}"#).unwrap();
        assert_eq!(get(&c, "sparkroom-state-v1").unwrap().unwrap(), r#"{"revision":1}"#);
        set(&c, "sparkroom-state-v1", r#"{"revision":2}"#).unwrap();
        assert_eq!(get(&c, "sparkroom-state-v1").unwrap().unwrap(), r#"{"revision":2}"#);
    }

    #[test]
    fn keys_are_independent_so_previous_snapshot_survives_a_write() {
        let c = conn();
        set(&c, "sparkroom-state-v1", "new").unwrap();
        set(&c, "sparkroom-before-restore-v1", "old").unwrap();
        assert_eq!(get(&c, "sparkroom-state-v1").unwrap().unwrap(), "new");
        assert_eq!(get(&c, "sparkroom-before-restore-v1").unwrap().unwrap(), "old");
    }

    #[test]
    fn hostile_keys_are_refused_rather_than_stored() {
        let c = conn();
        for key in ["", "a b", "a'b", "x/../y", &"k".repeat(200)] {
            assert!(get(&c, key).is_err(), "get should refuse {key:?}");
            assert!(set(&c, key, "v").is_err(), "set should refuse {key:?}");
        }
    }

    #[test]
    fn oversized_value_is_refused_and_leaves_previous_intact() {
        let c = conn();
        set(&c, "sparkroom-state-v1", "keep").unwrap();
        let huge = "x".repeat(MAX_VALUE_BYTES + 1);
        assert!(set(&c, "sparkroom-state-v1", &huge).is_err());
        assert_eq!(get(&c, "sparkroom-state-v1").unwrap().unwrap(), "keep");
    }
}
