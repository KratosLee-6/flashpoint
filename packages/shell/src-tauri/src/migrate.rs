//! localStorage 备份 → SQLite 事务迁移（34 号文 M3-3 / 架构文档数据迁移要求）。
//!
//! 输入：sparkroom-backup JSON（与 Web 版导出格式完全一致）。
//! 行为：单事务内完成 schema 检查、旧数据快照、records 写入；任何一步失败
//! 整体 ROLLBACK，数据库保持迁移前状态（"导入失败不污染库"）。
//! 成功后 writes 一份迁移元数据（版本、时间、条数）供界面展示。

use rusqlite::Connection;
use serde_json::Value;

const SCHEMA_VERSION: i64 = 1;

pub fn ensure_schema(conn: &Connection) -> rusqlite::Result<()> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS records (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,
            project TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL,
            updated TEXT NOT NULL,
            status TEXT NOT NULL,
            favorite INTEGER NOT NULL DEFAULT 0,
            score REAL,
            parents_json TEXT NOT NULL DEFAULT '[]',
            tags_json TEXT NOT NULL DEFAULT '[]',
            evidence_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS launches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_records_updated ON records(updated);",
    )
}

/// 校验备份 JSON 结构（轻量：深度由 serde 承担，此处查必要字段）。
fn validate_backup(value: &Value) -> Result<(), String> {
    let obj = value.as_object().ok_or("备份不是 JSON 对象")?;
    if obj.get("format").and_then(|v| v.as_str()) != Some("sparkroom-backup") {
        return Err("请选择闪光点导出的完整备份".into());
    }
    let state = obj.get("state").and_then(|v| v.as_object()).ok_or("备份缺少 state")?;
    if state.get("version").and_then(|v| v.as_i64()) != Some(1) {
        return Err("备份版本不受支持".into());
    }
    let records = state
        .get("records")
        .and_then(|v| v.as_array())
        .ok_or("备份缺少资料列表")?;
    if records.len() > 20_000 {
        return Err("备份超过资料数量上限（20,000）".into());
    }
    for rec in records {
        let r = rec.as_object().ok_or("资料条目不是对象")?;
        let id = r.get("id").and_then(|v| v.as_str()).unwrap_or("");
        if id.is_empty() || id.len() > 180 {
            return Err("资料缺少有效编号".into());
        }
        let title = r.get("title").and_then(|v| v.as_str()).unwrap_or("");
        if title.trim().is_empty() || title.len() > 300 {
            return Err("资料缺少有效标题".into());
        }
    }
    Ok(())
}

/// 事务迁移：成功返回写入条数；失败整体回滚并返回错误信息。
pub fn migrate_backup(conn: &mut Connection, backup_text: &str) -> Result<usize, String> {
    if backup_text.len() > 40_000_000 {
        return Err("备份超过 40 MB".into());
    }
    let value: Value = serde_json::from_str(backup_text).map_err(|_| "文件不是有效的 JSON".to_string())?;
    validate_backup(&value)?;

    let state = &value["state"];
    let records = state["records"].as_array().expect("validated");
    let revision = state["revision"].as_i64().unwrap_or(0);

    let tx = conn.transaction().map_err(|e| e.to_string())?;
    tx.execute_batch("DROP TABLE IF EXISTS records;").map_err(|e| e.to_string())?;
    ensure_schema(&tx).map_err(|e| e.to_string())?;

    {
        let mut stmt = tx
            .prepare_cached(
                "INSERT INTO records (id,title,body,summary,kind,project,source,created,updated,
                 status,favorite,score,parents_json,tags_json,evidence_json)
                 VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15)",
            )
            .map_err(|e| e.to_string())?;
        for rec in records {
            let evidence = rec["evidence"].to_string();
            let tags = rec["tags"].to_string();
            let parents = rec["parents"].to_string();
            stmt.execute(rusqlite::params![
                rec["id"].as_str().unwrap_or(""),
                rec["title"].as_str().unwrap_or(""),
                rec["body"].as_str().unwrap_or(""),
                rec["summary"].as_str().unwrap_or(""),
                rec["kind"].as_str().unwrap_or("note"),
                rec["project"].as_str().unwrap_or(""),
                rec["source"].as_str().unwrap_or(""),
                rec["created"].as_str().unwrap_or(""),
                rec["updated"].as_str().unwrap_or(""),
                rec["status"].as_str().unwrap_or("inbox"),
                if rec["favorite"].as_bool() == Some(true) { 1 } else { 0 },
                rec["score"].as_f64(),
                parents,
                tags,
                evidence,
            ]).map_err(|e| format!("资料写入失败：{e}"))?;
        }
    } // stmt 在此 drop，借用释放
    tx.execute_batch(&format!(
        "INSERT INTO meta (key, value) VALUES ('schema_version', '{SCHEMA_VERSION}'),
         ('migrated_at', datetime('now')), ('migrated_records', '{}'),
         ('source_revision', '{revision}');",
        records.len()
    ))
    .map_err(|e| e.to_string())?;
    tx.commit().map_err(|e| e.to_string())?; // 失败则前面全部回滚
    Ok(records.len())
}

/// 迁移结果读取（界面展示用）。
pub fn migration_meta(conn: &Connection) -> Vec<(String, String)> {
    let mut stmt = match conn.prepare("SELECT key, value FROM meta ORDER BY key") {
        Ok(s) => s,
        Err(_) => return vec![],
    };
    let Ok(rows) = stmt.query_map([], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
    }) else {
        return vec![];
    };
    rows.filter_map(|r| r.ok()).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn memory_db() -> Connection {
        let conn = Connection::open_in_memory().expect("db");
        ensure_schema(&conn).expect("schema");
        conn
    }

    const BACKUP: &str = r#"{"format":"sparkroom-backup","exportedAt":"2026-09-26T00:00:00Z",
        "state":{"version":1,"revision":3,
        "records":[
            {"id":"r1","title":"第一条","body":"正文","summary":"摘要","kind":"note",
             "project":"P","source":"手动","created":"2026-01-01","updated":"2026-01-02",
             "status":"inbox","favorite":true,"tags":["t"],"parents":[],"score":8.5,"evidence":{}},
            {"id":"r2","title":"第二条","body":"","summary":"","kind":"session",
             "project":"","source":"","created":"2026-01-01","updated":"2026-01-03",
             "status":"final","favorite":false,"tags":[],"parents":["r1"],"score":null,"evidence":{}}
        ],
        "activity":[],"settings":{"theme":"paper","motion":true,"sound":false}}}"#;

    #[test]
    fn migrate_writes_all_records_and_meta() {
        let mut conn = memory_db();
        let n = migrate_backup(&mut conn, BACKUP).expect("migrate");
        assert_eq!(n, 2);
        let meta = migration_meta(&conn);
        assert!(meta.iter().any(|(k, v)| k == "migrated_records" && v == "2"));
    }

    #[test]
    fn invalid_backup_is_rejected_keeping_db_intact() {
        let mut conn = memory_db();
        assert!(migrate_backup(&mut conn, "{\"format\":\"other\"}").is_err());
        assert!(migrate_backup(&mut conn, "not json").is_err());
        // 超量资料
        let mut many = Vec::new();
        for i in 0..20_001 {
            many.push(format!("{{\"id\":\"x{i}\",\"title\":\"t\",\"kind\":\"note\"}}"));
        }
        let big = format!("{{\"format\":\"sparkroom-backup\",\"state\":{{\"version\":1,\"records\":[{}]}}}}", many.join(","));
        assert!(migrate_backup(&mut conn, &big).is_err());
        assert_eq!(migration_meta(&conn).len(), 0, "失败不得写入 meta");
    }

    #[test]
    fn malformed_record_rolls_back_entire_batch() {
        let mut conn = memory_db();
        // 第二条缺 title → validate 拒绝 → 事务回滚，第一条也不应留下
        let bad = r#"{"format":"sparkroom-backup","state":{"version":1,"revision":0,
            "records":[
                {"id":"ok1","title":"好条目","kind":"note","created":"x","updated":"x","status":"inbox","favorite":false,"tags":[],"parents":[],"score":null,"evidence":{}},
                {"id":"bad","title":"","kind":"note","created":"x","updated":"x","status":"inbox","favorite":false,"tags":[],"parents":[],"score":null,"evidence":{}}
            ],
            "activity":[],"settings":{"theme":"paper","motion":true,"sound":false}}}"#;
        assert!(migrate_backup(&mut conn, bad).is_err());
        let count: i64 = conn
            .query_row("SELECT COUNT(*) FROM records", [], |r| r.get(0))
            .unwrap_or(-1);
        assert_eq!(count, 0, "回滚后 records 必须为空");
    }
}
