"""Import authorized group submission records. Never handle a VJudge password or cookie."""
import csv
import json
import os
from http.client import HTTPException, HTTPSConnection
from hashlib import sha256
from io import StringIO
import re
import time
from urllib.parse import urlsplit

from training import TrainingError, unlock_vjudge


COLUMNS = {
    "member": ("官网账号", "会员账号", "member", "site_user"),
    "handle": ("VJudge账号", "VJudge用户名", "vjudge", "vjudge_user", "user", "username", "author"),
    "run": ("提交编号", "提交ID", "run_id", "submission_id", "runid", "submissionid", "id"),
    "problem": ("题号", "题目编号", "题目ID", "problem", "problem_id", "problemid", "probnum"),
    "result": ("结果", "评测结果", "判题结果", "状态", "verdict", "result", "status"),
    "oj": ("oj",),
}
FIELDS = {name.lower(): field for field, names in COLUMNS.items() for name in names}
VERDICTS = {
    "ac": ("accepted", "通过", "正确"),
    "wa": ("wrong answer", "答案错误", "错误"),
    "tle": ("time limit exceeded", "超时"),
    "mle": ("memory limit exceeded",),
    "re": ("runtime error",),
    "ce": ("compilation error", "compile error"),
    "pe": ("presentation error",),
    "ole": ("output limit exceeded",),
    "failed": ("不通过", "未通过"),
}
RESULTS = {name: code for code, names in VERDICTS.items() for name in (code, *names)}


def configured():
    return bool(os.environ.get("VJUDGE_EXPORT_URL", "").strip())


def read_export():
    # Only the server operator can set this source. Never follow redirects with the credential.
    if not configured():
        raise TrainingError("尚未配置集训队的授权导出地址。")
    try:
        url = urlsplit(os.environ["VJUDGE_EXPORT_URL"].strip())
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.fragment:
            raise TrainingError("导出地址必须使用 HTTPS，且不能包含账号或密码。")
        headers = {"Accept": "text/csv, application/json, text/tab-separated-values"}
        token = os.environ.get("VJUDGE_EXPORT_TOKEN", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        client = HTTPSConnection(url.hostname, url.port or 443, timeout=8)
        try:
            client.request("GET", (url.path or "/") + ("?" + url.query if url.query else ""), headers=headers)
            response = client.getresponse()
            if response.status != 200 or "html" in response.getheader("Content-Type", "").lower():
                raise TrainingError("授权源未返回提交明细，请核实地址或访问权限。", 502)
            data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise TrainingError("导出文件超过 2 MB，请分批导入。")
            return data.decode("utf-8-sig")
        finally:
            client.close()
    except (ValueError, OSError, HTTPException) as exc:
        raise TrainingError("暂时无法读取授权源，请检查服务配置。原有数据未变。", 502) from exc


def columns(header):
    indexes = {}
    for i, name in enumerate(header):
        field = FIELDS.get(name)
        if not field:
            continue
        if field in indexes:
            raise TrainingError(f"「{COLUMNS[field][0]}」列重复。")
        indexes[field] = i
    for field in ("handle", "run", "problem", "result"):
        if field not in indexes:
            raise TrainingError(f"缺少「{COLUMNS[field][0]}」列。")
    if header[indexes["problem"]] != "probnum":
        indexes.pop("oj", None)
    return indexes


def json_rows(text):
    try:
        rows = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise TrainingError("JSON 提交明细格式有误。") from exc
    if isinstance(rows, dict):
        rows = rows.get("submissions", rows.get("data"))
    if not isinstance(rows, list) or not rows or len(rows) > 10000:
        raise TrainingError("请提供提交明细数组，每批最多 10000 条。")
    for line, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise TrainingError(f"第 {line} 条提交不是 JSON 对象。")
        keys = list(row)
        item = {}
        for field, i in columns([key.strip().lower() for key in keys]).items():
            value = row[keys[i]]
            if value is None and field == "member":
                continue
            if type(value) not in (str, int):
                raise TrainingError(f"第 {line} 条提交的「{COLUMNS[field][0]}」格式无效。")
            item[field] = str(value).strip()
        yield line, item


def csv_rows(text):
    text = text.lstrip("\ufeff")
    reader = csv.reader(StringIO(text, newline=""), delimiter="\t" if "\t" in text.split("\n", 1)[0] else ",",
                        strict=True)
    header = [name.strip().lower() for name in next(reader, [])]
    indexes = columns(header)
    for line, row in enumerate(reader, 2):
        if not any(item.strip() for item in row):
            continue
        if line > 10001:
            raise TrainingError("每批最多 10000 条，请拆分后导入。")
        if len(row) != len(header):
            raise TrainingError(f"第 {line} 行的列数和表头不一致。")
        yield line, {field: row[i].strip() for field, i in indexes.items()}


def records(text):
    source = text.lstrip("\ufeff \t\r\n")
    rows = json_rows(source) if source.startswith(("[", "{")) else csv_rows(text)
    for line, item in rows:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", item["handle"]):
            raise TrainingError(f"第 {line} 行的 VJudge 账号无效。")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item["run"]):
            raise TrainingError(f"第 {line} 行需要唯一的提交编号。")
        problem = item["problem"]
        if "oj" in item:
            oj = item["oj"]
            if not oj or not problem:
                raise TrainingError(f"第 {line} 行的题库或题号为空。")
            problem = f"{oj}-{problem}"
        if not problem.isprintable() or not 1 <= len(problem) <= 128:
            raise TrainingError(f"第 {line} 行的题号无效。")
        verdict = RESULTS.get(item["result"].lower())
        if not verdict:
            raise TrainingError(f"第 {line} 行不是可识别的最终判题结果，请核对后再导入。")
        yield line, item.get("member"), item["handle"], item["run"], problem, verdict


def match_accounts(db, rows, mapping):
    """Resolve one binding per handle, even when the first row omits its member."""
    if not isinstance(mapping, dict) or any(not isinstance(name, str) for name in mapping.values()):
        raise TrainingError("请核对会员账号。")
    names = {}
    for handle, name in mapping.items():
        key = handle.lower()
        name = name.strip()
        if name and names.setdefault(key, name).lower() != name.lower():
            raise TrainingError("同一个 VJudge 账号不能指定多个官网账号。")
    handles = {}
    for line, name, handle, *_ in rows:
        key = handle.lower()
        handles.setdefault(key, (line, handle))
        if name and names.setdefault(key, name).lower() != name.lower():
            raise TrainingError(f"第 {line} 行的 VJudge 账号对应多个官网账号。")

    accounts, assigned, unmatched = {}, set(), []
    for key, (line, handle) in handles.items():
        name = names.get(key)
        account = db.execute("""
            SELECT u.id,member_name(u.username_box) AS username,judge_name(v.handle_box) AS handle,a.revision
            FROM vjudge_accounts v
            JOIN users u ON v.user_id=u.id JOIN account_access a ON a.user_id=u.id
            WHERE v.handle=judge_tag(?)
        """, (handle,)).fetchone()
        if account:
            if name and account["username"].lower() != name.lower():
                raise TrainingError(f"第 {line} 行的 VJudge 账号已关联其他会员。")
        elif not name:
            unmatched.append(key)
            continue
        else:
            account = db.execute("""
                SELECT u.id,member_name(u.username_box) AS username,judge_name(v.handle_box) AS handle,a.revision
                FROM users u
                JOIN account_access a ON a.user_id=u.id
                LEFT JOIN vjudge_accounts v ON v.user_id=u.id
                WHERE u.username=member_tag(?)
            """, (name,)).fetchone()
            if not account:
                raise TrainingError(f"第 {line} 行无法匹配会员，首次导入须填写已注册的官网账号。")
            if account["handle"] or account["id"] in assigned:
                raise TrainingError(f"第 {line} 行的会员已关联其他 VJudge 账号。")
        assigned.add(account["id"])
        accounts[key] = {**account, "handle": account["handle"] or handle}
    return accounts, sorted(unmatched)


def new_runs(db, rows, accounts):
    """Compare both within the file and against earlier imports, in bounded SQL batches."""
    runs = {}
    for line, _, handle, run, problem, verdict in rows:
        uid = accounts[handle.lower()]["id"]
        entry = (uid, problem, int(verdict == "ac"), verdict)
        if run in runs and runs[run][1] != entry:
            raise TrainingError(f"第 {line} 行的提交编号与文件内的其他记录冲突。")
        runs[run] = (line, entry)

    ids = list(runs)
    for start in range(0, len(ids), 500):
        batch = ids[start:start+500]
        params = ",".join("?" for _ in batch)
        for old in db.execute(f"""
            SELECT run_id,user_id,problem,accepted,verdict FROM vjudge_runs WHERE run_id IN ({params})
        """, batch):
            line, entry = runs.pop(old["run_id"])
            identity = (old["user_id"], old["problem"], old["accepted"])
            if identity != entry[:3] or (old["verdict"] is not None and old["verdict"] != entry[3]):
                raise TrainingError(f"第 {line} 行的提交编号与已有记录冲突，请核对题号、账号及结果。")
    return [(run, *entry) for run, (_, entry) in runs.items()]


def import_records(db, value):
    text = value.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 2_000_000:
        raise TrainingError("请提供不超过 2 MB 的提交明细。")
    try:
        raw = text.encode("utf-8")
        if len(raw) > 2_000_000:
            raise TrainingError("文件超过 2 MB，请分批导入。")
        rows = list(records(text))
    except (csv.Error, UnicodeError) as exc:
        raise TrainingError("无法读取文件，请检查 UTF-8 编码及 CSV 引号。") from exc
    if not rows:
        raise TrainingError("请提供含提交明细的文件。")

    accounts, unmatched = match_accounts(db, rows, value.get("mapping", {}))
    if unmatched and value.get("action") == "preview":
        return {"unmatched": unmatched}
    if unmatched:
        raise TrainingError("还有未关联的 VJudge 账号。")

    # Preview is read-only. Confirmation recomputes the same plan under BEGIN IMMEDIATE.
    additions = new_runs(db, rows, accounts)
    matches = {a["id"]: {"username": a["username"], "handle": a["handle"], "added": 0}
               for a in accounts.values()}
    for _, uid, *_ in additions:
        matches[uid]["added"] += 1
    revisions = [(key, account["id"], account["revision"]) for key, account in accounts.items()]
    digest = sha256(raw)
    digest.update(json.dumps([revisions, [run[0] for run in additions]]).encode())
    preview = digest.hexdigest()
    if value.get("action") != "preview":
        if value.get("action") != "import" or value.get("preview") != preview:
            raise TrainingError("明细或账号已变化，请重新预览。", 409)
        now = int(time.time())
        changed = [uid for uid, match in matches.items() if match["added"]]
        db.executemany("""
            INSERT INTO vjudge_accounts(user_id,handle,updated_at,handle_box)
            VALUES (?1,judge_tag(?2),?3,judge_seal(?2))
            ON CONFLICT(user_id) DO UPDATE SET updated_at=excluded.updated_at
        """, [(uid, matches[uid]["handle"], now) for uid in changed])
        db.executemany("""
            INSERT INTO vjudge_runs(run_id,user_id,problem,accepted,verdict) VALUES (?,?,?,?,?)
        """, additions)
        for uid in changed:
            unlock_vjudge(db, uid)
    return {"added": len(additions), "skipped": len(rows) - len(additions), "preview": preview,
            "matches": list(matches.values())}
