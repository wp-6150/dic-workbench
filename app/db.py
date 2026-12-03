#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SQLite 层 —— 只放「记录」，绝不放「资料」。

硬规矩（照抄英语工作台，理由一样）：
  · `dic.db` 是**记录**：实验、采集登记、上传登记、同步日志、冲突台账。
    一旦生成就绝不能被重新解析资料的过程覆盖。
  · 资料在 `data/*.json`（流程、术语、上传类型、成员），随时可以重新生成，两者物理分离。
  · WAL 模式 + busy_timeout：三台电脑同时读写不会 database is locked。
  · 所有写操作短事务（with tx()），不开长事务、不跨请求持有连接。

实验板块默认是**空的**：`lab` 表建好但一条不塞。内容由使用者自己添加
（项目名称 / 流程 / 实验数据 / 结果），这是本项目刻意的设计——见 设计描述.md。
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from contextlib import contextmanager

import paths as _paths

ROOT = _paths.APP_ROOT                      # 可写数据所在目录（打包后 = exe 旁边）
# 记录库路径。默认就是项目根的 dic.db；`scripts/smoke_api.py` 用 DIC_DB_PATH
# 指向临时文件，好处是**跑端到端自检不会往真库里留下测试数据**。
DB_PATH = os.environ.get("DIC_DB_PATH") or _paths.DB_PATH

_local = threading.local()

SCHEMA = """
-- 拍摄组（2026-11-29）：一次手动拍照 = 一对空目录「日期_时分_L / _R」。
-- 这里只记路径；张数每次读接口时现扫目录，不写死（用户：张数不固定）。
CREATE TABLE IF NOT EXISTS lab_capture (
    id         TEXT PRIMARY KEY,
    lab_id     TEXT NOT NULL REFERENCES lab(id),
    session    TEXT NOT NULL,                  -- 20261129_1430
    dir_l      TEXT NOT NULL DEFAULT '',
    dir_r      TEXT NOT NULL DEFAULT '',
    note       TEXT NOT NULL DEFAULT '',
    -- 棋盘格规格（2026-12-01）：建组时三样必填，采集台与标定程序靠它把像素换算成毫米。
    -- 默认 0 = 老库升级上来的那一批，当时还没有这一栏；页面按「没写规格」显示。
    board_cols INTEGER NOT NULL DEFAULT 0,     -- 列方向内角点个数
    board_rows INTEGER NOT NULL DEFAULT 0,     -- 行方向内角点个数
    square_mm  REAL    NOT NULL DEFAULT 0,     -- 方格边长（毫米）
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cap_lab ON lab_capture(lab_id);

-- 实验方案等附件（2026-11-29）：文件落 uploads/lab-files/<lab>/，库里只留元数据。
CREATE TABLE IF NOT EXISTS lab_file (
    id         TEXT PRIMARY KEY,
    lab_id     TEXT NOT NULL REFERENCES lab(id),
    name       TEXT NOT NULL,                  -- 原文件名，下载时还给它
    ext        TEXT NOT NULL DEFAULT '',
    bytes      INTEGER NOT NULL DEFAULT 0,
    sha256     TEXT NOT NULL DEFAULT '',
    path       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_file_lab ON lab_file(lab_id);

-- 三段式标定（2026-11-29，用户决策 11）：获取相机 → 单目标定 → 双目标定。
-- 一段一行；payload 存该段的数值（内参、畸变、R/t、重投影误差…），stage 决定它是哪一段。
CREATE TABLE IF NOT EXISTS calib_stage (
    id         TEXT PRIMARY KEY,
    lab_id     TEXT NOT NULL REFERENCES lab(id),
    stage      TEXT NOT NULL,                  -- cameras / mono / stereo
    side       TEXT NOT NULL DEFAULT '',       -- mono 段：L 或 R；其余段留空
    payload    TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_stage_lab ON calib_stage(lab_id, stage);

PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

-- ===========================================================================
-- 实验（唯一由使用者「填内容」的表，初始为空）
-- steps / data / results 三列存 JSON 文本，结构见 data/schema.json
-- ===========================================================================
CREATE TABLE IF NOT EXISTS lab (
    id          TEXT PRIMARY KEY,             -- lab-0001
    seq         INTEGER NOT NULL DEFAULT 0,   -- 排序用
    part        TEXT NOT NULL DEFAULT 'A',    -- 属于哪个部分：A | B | C
    name        TEXT NOT NULL,                -- 项目名称
    goal        TEXT,                         -- 目的 / 想验证什么
    method      TEXT,                         -- 方法一句话
    steps       TEXT NOT NULL DEFAULT '[]',   -- JSON [{no,title,detail}]
    data        TEXT NOT NULL DEFAULT '[]',   -- JSON [{name,value,unit,note}]
    results     TEXT NOT NULL DEFAULT '[]',   -- JSON [{key,value,verdict,note}]
    status      TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned','running','done','blocked','dropped')),
    owner       TEXT,                         -- A | B | C（执行人，与 part 无关）
    tags        TEXT NOT NULL DEFAULT '[]',   -- JSON 数组
    origin      TEXT NOT NULL DEFAULT 'self'  -- self 自己建的 | teacher 老师发布
                CHECK (origin IN ('self','teacher')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_lab_status ON lab(status);
CREATE INDEX IF NOT EXISTS idx_lab_part ON lab(part);
CREATE INDEX IF NOT EXISTS idx_lab_seq ON lab(seq);

-- ===========================================================================
-- ① 采集登记：谁、什么时候、交了什么（散斑图 / 棋盘格图）
-- ===========================================================================
CREATE TABLE IF NOT EXISTS sample_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    member      TEXT NOT NULL,                -- A | B | C
    kind        TEXT NOT NULL
                CHECK (kind IN ('speckle','chessboard')),
    shot_count  INTEGER NOT NULL DEFAULT 0,
    path        TEXT,                         -- 相对数据包的路径
    sha256      TEXT,
    note        TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_sample_member ON sample_log(member, kind);

-- ===========================================================================
-- ② 上传登记：DIC 结果上传后按「实验类型 + 用户」归档
-- ===========================================================================
CREATE TABLE IF NOT EXISTS upload_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    data_no     TEXT,                         -- D001
    lab_type    TEXT NOT NULL,                -- 实验类型，如 calibration / displacement
    lab_id      TEXT,                         -- 关联 lab.id（可空）
    member      TEXT NOT NULL,
    version     TEXT NOT NULL DEFAULT 'v1.0',
    date        TEXT NOT NULL,
    files       TEXT NOT NULL DEFAULT '[]',   -- JSON [{name,rel,sha256,size}]
    summary     TEXT,                         -- 摘要描述
    metrics     TEXT,                         -- 结果指标，如 rms_px=0.24; fx=1250.31
    params_ref  TEXT,                          -- 必填：参数引用（哪一版标定参数）
    hardware    TEXT,
    note        TEXT,
    archive_path TEXT NOT NULL,               -- 自动拼接，不许手填
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_upload_type ON upload_log(lab_type, member);

-- ===========================================================================
-- ③ 同步日志与冲突台账
-- ===========================================================================
CREATE TABLE IF NOT EXISTS sync_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    channel     TEXT NOT NULL CHECK (channel IN ('smb','git')),
    action      TEXT NOT NULL,                -- pull | push | scan
    endpoint    TEXT,
    file_count  INTEGER NOT NULL DEFAULT 0,
    bytes       INTEGER NOT NULL DEFAULT 0,
    result      TEXT NOT NULL DEFAULT 'ok',   -- ok | partial | failed
    message     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS conflict (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL
                CHECK (kind IN ('param','image','result')),
    path        TEXT NOT NULL,
    field       TEXT,                         -- 参数类冲突才有
    ours        TEXT,
    theirs      TEXT,
    members     TEXT,                         -- JSON 数组
    resolution  TEXT NOT NULL DEFAULT 'open', -- open | kept_both | taken_newer | manual
    decided_by  TEXT,
    decided_at  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_conflict_res ON conflict(resolution);

-- ===========================================================================
-- 子步骤进度（A1–A5）与元信息
-- ===========================================================================
CREATE TABLE IF NOT EXISTS step_progress (
    step_id     TEXT PRIMARY KEY,             -- a1..a5
    status      TEXT NOT NULL DEFAULT 'todo'
                CHECK (status IN ('todo','doing','done','blocked','na')),
    note        TEXT,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- ===========================================================================
-- ④ 老师：讲义 → 自动生成名词卡草稿 → 审阅发布 → 布置任务 / 实验
--    讲义与草稿是「记录」（老师输入，不可再生）；发布后的名词卡落到
--    data/terms.json（资料），发布动作在 content_audit 留台账 + 备份。
-- ===========================================================================
CREATE TABLE IF NOT EXISTS handout (
    id          TEXT PRIMARY KEY,             -- ho-0001
    seq         INTEGER NOT NULL DEFAULT 0,
    title       TEXT NOT NULL,                -- 讲义标题
    part        TEXT NOT NULL DEFAULT 'A',    -- 归属部分 A | B | C
    body        TEXT NOT NULL DEFAULT '',     -- 讲义正文（markdown + $公式$）
    files       TEXT NOT NULL DEFAULT '[]',   -- JSON [{name,rel,size}]
    author      TEXT NOT NULL DEFAULT '指导教师',
    gen_count   INTEGER NOT NULL DEFAULT 0,   -- 最近一次生成出的候选卡数
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_handout_part ON handout(part);

CREATE TABLE IF NOT EXISTS term_draft (
    id          TEXT PRIMARY KEY,             -- td-0001
    seq         INTEGER NOT NULL DEFAULT 0,
    handout_id  TEXT,                         -- 来源讲义
    part        TEXT NOT NULL DEFAULT 'A',
    grp         TEXT NOT NULL DEFAULT '讲义提取',  -- 分组（避开 SQL 关键字 group）
    term        TEXT NOT NULL,
    en          TEXT NOT NULL DEFAULT '',
    prereq      TEXT NOT NULL DEFAULT '[]',
    def         TEXT NOT NULL DEFAULT '',     -- ① 定义（讲义原句）
    plain       TEXT NOT NULL DEFAULT '',     -- ② 通俗化解释（人写，引擎留空）
    analogy     TEXT NOT NULL DEFAULT '',     -- 已废除，保留列以兼容老库；不再读写
    formula     TEXT NOT NULL DEFAULT '',     -- 折叠：公式
    code        TEXT NOT NULL DEFAULT '',     -- 折叠：代码落点
    quiz        TEXT NOT NULL DEFAULT '',     -- ⑤ 自测题
    quiz_auto   INTEGER NOT NULL DEFAULT 0,   -- 1 = 自测题由模板生成（讲义里没写问句）
    evidence    TEXT NOT NULL DEFAULT '{}',   -- JSON {def:"原文", formula:"原文"} 来源可追溯
    coverage    INTEGER NOT NULL DEFAULT 0,   -- 抽到内容的段数 0..5
    needs       TEXT NOT NULL DEFAULT '[]',   -- JSON 缺失段名，如 ["plain","formula"]
    confidence  TEXT NOT NULL DEFAULT 'low'
                CHECK (confidence IN ('high','mid','low')),
    origin      TEXT NOT NULL DEFAULT 'auto'  -- auto 机器初稿 | manual 老师手写
                CHECK (origin IN ('auto','manual')),
    status      TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','published','discarded')),
    published_id TEXT,                        -- 发布后 data/terms.json 里的 id
    dup_with    TEXT NOT NULL DEFAULT '',     -- 与已有术语卡同名时，那张卡的 id（不许静默覆盖）
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_draft_status ON term_draft(status);
CREATE INDEX IF NOT EXISTS idx_draft_handout ON term_draft(handout_id);

CREATE TABLE IF NOT EXISTS task (
    id          TEXT PRIMARY KEY,             -- tk-0001
    seq         INTEGER NOT NULL DEFAULT 0,
    part        TEXT NOT NULL DEFAULT 'A',
    title       TEXT NOT NULL,
    brief       TEXT NOT NULL DEFAULT '',     -- 要求说明
    steps       TEXT NOT NULL DEFAULT '[]',   -- JSON [{no,title,detail}]
    due         TEXT NOT NULL DEFAULT '',     -- 截止日期 YYYY-MM-DD（可空）
    lab_id      TEXT NOT NULL DEFAULT '',     -- 关联的实验（可空）
    status      TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open','doing','done','closed')),
    author      TEXT NOT NULL DEFAULT '指导教师',
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_task_status ON task(status);

-- 内容台账：任何「改资料」的发布动作都留一条（改前备份，改后可回溯）
CREATE TABLE IF NOT EXISTS content_audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    action      TEXT NOT NULL,                -- publish_term | publish_lab | publish_task
    target      TEXT NOT NULL,                -- 被改的文件，如 data/terms.json
    ref         TEXT,                         -- 术语 id / lab id
    source      TEXT,                         -- 讲义 id 或任务 id
    backup      TEXT,                         -- 改前备份文件名
    detail      TEXT,
    actor       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 复述记录（升级描述 §3.1 教学闭环）。
-- 一条 = 一次复述提交；只有四项全过（mastered=1）才算「已掌握」，其余一律 0。
-- 答案原文只留 answer_json 一份（学生自己回看），评分与缺口由 app/learn.py 离线算出来存这里。
CREATE TABLE IF NOT EXISTS learn_recite (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    term_id      TEXT NOT NULL,               -- data/terms.json 里的卡 id，如 t17
    part         TEXT NOT NULL DEFAULT 'A',
    member       TEXT,                        -- 谁复述的（工作台没有登录，手填）
    answer_json  TEXT NOT NULL DEFAULT '{}',  -- {q1..q4} 四问原文
    score_json   TEXT NOT NULL DEFAULT '{}',  -- learn.score() 的完整结果
    accuracy     REAL NOT NULL DEFAULT 0,
    structure    REAL NOT NULL DEFAULT 0,
    terms        REAL NOT NULL DEFAULT 0,
    transfer     INTEGER NOT NULL DEFAULT 0,
    mastered     INTEGER NOT NULL DEFAULT 0,  -- 1=四项全过且有可复现证据；0=未掌握
    gap          TEXT,                        -- 最关键的一处缺口
    next_question TEXT,
    attempt      INTEGER NOT NULL DEFAULT 1,  -- 同一张卡第几次复述
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_recite_term ON learn_recite(term_id);
CREATE INDEX IF NOT EXISTS idx_recite_created ON learn_recite(created_at);

-- 章节阅读进度（2026-10）：**「进程展示」= 学生自己学到哪了**，不是流水线跑到哪了
-- （流水线的进度在 工作台-总进度仪表盘.html，是另一回事）。
-- 为什么单独一张表而不是塞进 learn_recite：复述是**针对术语卡**的一次性动作，
-- 而阅读是**针对讲义小节**的状态（未读 → 在读 → 已懂），两者不是同一粒度，
-- 合并会让「这节我读懂了但还没自测」无处安放。
-- 章节一的进度条分母 = 讲义解析出的小节数，分子 = status='已懂' 的条数。
CREATE TABLE IF NOT EXISTS section_read (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    section_id  TEXT NOT NULL,                -- 讲义小节的稳定 id，如 ch1-2-3（第1章 2.3 节）
    chapter     TEXT NOT NULL DEFAULT '',     -- 归属章节，如 章节一
    book        TEXT NOT NULL DEFAULT '',     -- 归属第N章，如 第2章 单目相机成像模型
    title       TEXT NOT NULL DEFAULT '',     -- 小节标题，如 2.3 内参与外参（矩阵）
    status      TEXT NOT NULL DEFAULT '未读'   -- 未读 | 在读 | 已懂
                CHECK (status IN ('未读','在读','已懂')),
    member      TEXT,                         -- 谁读的（工作台没有登录，手填；与 learn_recite.member 同一约定）
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(section_id, member)
);
CREATE INDEX IF NOT EXISTS idx_section_book ON section_read(book);

-- 用户反馈（迭代15）：**同学/老师直接提的意见**。
-- 为什么要有它：迭代环的输入一直是"按六个画像代写的事件"（见 out/迭代10、迭代11 的 events.json），
-- 优先级公式算得再准，输入是编的，输出就只是"我以为的痛点"。这张表是**真人输入口**。
-- 字段刻意对齐《agent小组-体验反馈迭代.md》§2 的事件格式 ——
-- 导出成 NDJSON 后可以直接进 out/迭代NN-*/events.json 池子，不用再转一道。
CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    persona     TEXT NOT NULL DEFAULT 'unknown',  -- sprint/fragment/newbie/scholar/cross/rush/teacher/unknown
    screen      TEXT NOT NULL DEFAULT '',         -- 提的时候在哪个页面（#overview / #a-terms …）
    task        TEXT NOT NULL DEFAULT '',         -- 你当时想干什么
    observed    TEXT NOT NULL,                    -- 实际发生了什么（**只写现象，不写方案**）
    expectation TEXT NOT NULL DEFAULT '',         -- 你期望它怎么样
    friction    TEXT NOT NULL DEFAULT '',         -- 误触 | 找不到 | 慢 | 看不懂 | 打断
    severity    INTEGER NOT NULL DEFAULT 2,       -- 1~5，与迭代表一致
    contact     TEXT NOT NULL DEFAULT '',         -- 可选：想被回访就留联系方式
    ua          TEXT NOT NULL DEFAULT '',         -- 浏览器/系统；只帮复现，不做统计
    status      TEXT NOT NULL DEFAULT 'new',      -- new | triaged | fixed | wontfix
    note        TEXT NOT NULL DEFAULT '',         -- 处理批注（谁、为什么这么处理）
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at);
CREATE INDEX IF NOT EXISTS idx_feedback_status ON feedback(status);
"""


def connect() -> sqlite3.Connection:
    """每个线程一个连接（FastAPI 同步端点跑在线程池里）。"""
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=8000")   # 关键：多机同时写时等锁而不是直接报错
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


@contextmanager
def tx():
    """短事务：with tx() as conn: ... 出错自动回滚。"""
    conn = connect()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


# 后续版本给已存在的表新增的列。CREATE TABLE IF NOT EXISTS 不会补列，
# 所以这里显式列出 —— 老库升级靠它（新人拿到的是新库，走 CREATE TABLE）。
ADDED_COLUMNS = (
    ("lab", "part", "TEXT NOT NULL DEFAULT 'A'"),
    ("lab", "origin", "TEXT NOT NULL DEFAULT 'self'"),
    ("term_draft", "quiz_auto", "INTEGER NOT NULL DEFAULT 0"),
    ("term_draft", "dup_with", "TEXT NOT NULL DEFAULT ''"),
    # 「定义」列（2026-10 卡片模型改定：定义 + 通俗化解释）。
    # 老库的 term_draft 里没有它，而 CREATE TABLE IF NOT EXISTS 不会补列 —— 靠这一行升级。
    ("term_draft", "def", "TEXT NOT NULL DEFAULT ''"),
    # 2026-11-29：实验删除改成「归档」——打时间戳而不是 DELETE，页面能恢复。
    ("lab", "deleted_at", "TEXT"),
    # 2026-12-01：照片分组要记棋盘格规格。老库的 lab_capture 没有这三列，
    # CREATE TABLE IF NOT EXISTS 不会补列 —— 靠这三行升级（列已在就跳过）。
    ("lab_capture", "board_cols", "INTEGER NOT NULL DEFAULT 0"),
    ("lab_capture", "board_rows", "INTEGER NOT NULL DEFAULT 0"),
    ("lab_capture", "square_mm", "REAL NOT NULL DEFAULT 0"),
)


def _columns(conn, table: str) -> set:
    try:
        return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    except sqlite3.OperationalError:
        return set()


def init_db() -> None:
    """建库建表。幂等，每次启动都能跑；**不会删除任何已有数据**。"""
    conn = connect()
    # 先补 lab 的列再跑 SCHEMA —— SCHEMA 里的 idx_lab_part 依赖 part
    for table, col, decl in ADDED_COLUMNS[:2]:
        if not _columns(conn, table) or col in _columns(conn, table):
            continue
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        except sqlite3.OperationalError:
            pass
    conn.executescript(SCHEMA)
    # 再补其余列（表刚建出来的时候就已经带全列，这里只对老库生效）
    for table, col, decl in ADDED_COLUMNS:
        cols = _columns(conn, table)
        if cols and col not in cols:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            except sqlite3.OperationalError:
                pass
    conn.execute(
        "INSERT INTO app_meta(key, value) VALUES('schema_version', '7') "
        "ON CONFLICT(key) DO UPDATE SET value='7'"
    )


def health() -> dict:
    """服务与记录库的体检。

    `latency_ms` 是**这一次体检本身**的耗时（连接 + 全部计数查询）——
    它同时是"记录库还活着吗"的指标：多人共用同一个数据目录时，如果这个数突然从个位数
    涨到几百毫秒，说明有别的进程在长时间占着写锁（WAL 下读不受影响，
    但 `busy_timeout` 兜不住的极端情况会先在这里露头）。
    """
    t0 = time.perf_counter()
    conn = connect()
    tables = [r["name"] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )]
    size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
    return {
        "path": DB_PATH,
        "size": size,
        "tables": tables,
        "lab": conn.execute("SELECT COUNT(*) c FROM lab").fetchone()["c"],
        "handout": conn.execute("SELECT COUNT(*) c FROM handout").fetchone()["c"],
        "draft_draft": conn.execute(
            "SELECT COUNT(*) c FROM term_draft WHERE status='draft'").fetchone()["c"],
        "task_open": conn.execute(
            "SELECT COUNT(*) c FROM task WHERE status IN ('open','doing')").fetchone()["c"],
        "upload_log": conn.execute("SELECT COUNT(*) c FROM upload_log").fetchone()["c"],
        "conflict_open": conn.execute(
            "SELECT COUNT(*) c FROM conflict WHERE resolution='open'").fetchone()["c"],
        "recite": conn.execute("SELECT COUNT(*) c FROM learn_recite").fetchone()["c"],
        "recite_mastered": conn.execute(
            "SELECT COUNT(*) c FROM learn_recite WHERE mastered=1").fetchone()["c"],
        # 迭代15：真人反馈条数 —— 迭代报告要拿它算"这轮的输入里有多少是真人的"
        "feedback_new": conn.execute(
            "SELECT COUNT(*) c FROM feedback WHERE status='new'").fetchone()["c"],
        "feedback_all": conn.execute("SELECT COUNT(*) c FROM feedback").fetchone()["c"],
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


if __name__ == "__main__":
    init_db()
    import json
    print(json.dumps(health(), ensure_ascii=False, indent=2))
