"""Exercise the public HTTP contract with disposable accounts only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from itertools import combinations
from math import gcd, lcm
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import secrets
import sys
import unittest

from check_preview import Client, SITE, serve, upload

sys.path.insert(0, str(SITE))
from association import database, initialize, insert_user
import practice
import training
import vjudge_import


PRACTICE = "/api/training/practice"
AWARD = "/api/training/award"
ADMIN = "/api/admin/training"
RECORDS = "官网账号,VJudge账号,提交编号,题号,结果\nlearner,student1,800,A,WA\nlearner,student1,801,A,AC\nlearner,student1,802,A,AC\nlearner,student1,803,B,WA"


def solve_intro(q):
    if q["kind"] == "trace":
        x = q["seed"]
        for n in q["values"]:
            if q["level"] == 1:
                x += n % 3
            elif q["level"] == 2:
                x = (2*x + n) % 13
            else:
                x = x // 2 if n % 2 else x + n
        return x
    if q["kind"] == "bits":
        return q["goal"] ^ q["mask"]
    return gcd(q["a"], q["b"]) if q["operation"] == "gcd" else lcm(q["a"], q["b"]) * q["times"]


class TrainingTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = Path(stack.enter_context(TemporaryDirectory()))
        self.db = directory / "association.sqlite3"
        initialize(self.db)
        password = secrets.token_urlsafe(20)
        with database(self.db) as db:
            insert_user(db, "demo001", password, "admin")
            self.uid = insert_user(db, "learner", password, "member")["id"]
            insert_user(db, "other", password, "member")
        port = stack.enter_context(serve(directory))
        self.anonymous = Client(port)
        self.admin, self.user, self.other = (Client(port) for _ in range(3))
        for client, name in [(self.admin,"demo001"),(self.user,"learner"),(self.other,"other")]:
            client.request("/api/login", 200, {"username": name, "password": password})

    def status(self, client=None):
        return (client or self.user).request("/api/training", 200)[1]

    def submit(self, question, answer, status=200):
        return self.user.request(PRACTICE, status, {"topic": "intro", "action": "answer",
                                        "token": question["token"], "answer": answer})[1]

    def import_rows(self, text, extra=None):
        value = {"text":text, **(extra or {})}
        data = self.admin.request(ADMIN, 200, {"action":"preview", **value})[1]
        return self.admin.request(ADMIN, 200, {"action":"import", **value, "preview":data["preview"]})[1]

    def test_adaptive_grading_and_retries(self):
        q = self.user.request(PRACTICE, 200, {"action":"open", "topic":"intro"})[1]
        self.assertNotIn("answer", q)
        self.submit(q, True, 400)
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        wrong = self.submit(q, 999)
        self.assertFalse(wrong["correct"])
        self.assertNotIn("achievementPending", wrong)
        self.assertTrue(self.submit(q, solve_intro(q))["correct"])
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.submit(q, 1, 409)
        for _ in range(3):
            q = self.user.request(PRACTICE, 200, {"action":"next", "topic":"intro", "token":q["token"]})[1]
            result = self.submit(q, solve_intro(q))
            self.assertTrue(result["correct"])
        self.assertEqual(result["level"], 2)
        report = self.status()
        self.assertEqual(report["practice"], {"attempted":4,"solved":4,"submissions":5,"topics":1,"best":3})
        self.assertIsNone(report["vjudge"])
        self.assertEqual(report["badges"], [])
        self.assertNotIn("achievementPending", self.user.request("/api/session/heartbeat",200,{})[1])
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.assertEqual(self.status(self.other)["practice"]["solved"], 0)

    def test_training_achievements_use_confirmed_group_runs_only(self):
        # A member may have cleared every old practice goal before joining the group.
        with database(self.db) as db:
            db.executemany("""INSERT INTO practice
                (user_id,topic,question,token,attempted,solved,submissions,best)
                VALUES (?,?,'{}','old',30,30,35,5)""", [(self.uid, t) for t in practice.TOPICS])
        header = "member,username,runId,problem,verdict\n"
        first = header + "learner,student1,1,A,WA"
        self.admin.request(ADMIN, 200, {"action":"preview","text":first})
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.assertEqual(self.status()["badges"], [])
        self.import_rows(first)
        earned = lambda: {b["code"] for b in self.status()["badges"] if b["earned"]}
        self.assertEqual(earned(), {"first"})
        before = self.status()["badges"]
        q = self.user.request(PRACTICE, 200, {"action":"open","topic":"intro"})[1]
        self.assertNotIn("achievementPending", self.submit(q, solve_intro(q)))
        self.assertEqual(self.status()["badges"], before)
        award = self.user.request(AWARD, 200, {"action":"claim"})[1]
        self.assertEqual(award["title"], "Hello World！")
        self.user.request(AWARD, 200, {"action":"shown", "lease":award["lease"]})
        self.import_rows(first)
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.import_rows(header + "\n".join(f"learner,student1,{i},A,AC" for i in range(2,11)))
        self.assertEqual(earned(), {"first","vj-first","ten"})
        self.import_rows(header + "learner,student1,11,B,AC\nlearner,student1,12,C,AC\nlearner,student1,13,D,WA")
        self.assertEqual(earned(), {"first","vj-first","ten","explore","streak"})
        self.import_rows(header + "\n".join(f"learner,student1,{i},P{i},AC" for i in range(14,101)))
        badges = self.status()["badges"]
        self.assertEqual(len(badges), 9)
        self.assertTrue(all(b["source"] == "vjudge" and b["current"] == b["goal"] and b["earned"]
                            for b in badges))
        self.assertEqual(self.status(self.other)["badges"], [])

    def test_publication_visibility_and_first_success(self):
        report = self.status(self.admin)
        self.assertTrue(report["showAll"])
        self.assertEqual(len(report["badges"]), 11)
        self.assertEqual(sum(b["source"] == "vjudge" for b in report["badges"]), 9)
        self.assertTrue(all(b["earned"] is None for b in report["badges"]))
        forged = self.user.request("/api/training?role=admin&showAll=true", 200)[1]
        self.assertFalse(forged["showAll"])
        self.assertEqual(forged["badges"], [])
        self.assertNotIn("有用的分享", str(forged))
        endpoint = "/api/entries"
        post = {"kind":"post", "category":"学习交流", "title":"笔记", "body":"内容"}
        resource = {"kind":"resource", "category":"课程资料", "title":"读书笔记"}
        self.user.request(endpoint, 400, {**post, "body":""})
        self.user.request(endpoint, 400, resource)
        self.assertEqual(self.status()["badges"], [])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.user.request(endpoint, 201, post)[1], range(2)))
        self.assertEqual(sum(bool(r.get("achievementPending")) for r in results), 1)
        self.assertEqual([b["title"] for b in self.status()["badges"]], ["迈出第一步！"])
        for entry in results:
            self.admin.request(f"/api/admin/entries/{entry['id']}", 200, {"action":"delete"})
        self.assertNotIn("achievementPending", self.user.request(endpoint, 201, post)[1])
        resource["attachment"] = upload("demo.txt", b"notes")
        self.assertTrue(self.user.request(endpoint, 201, resource)[1]["achievementPending"])
        self.assertNotIn("achievementPending", self.user.request(endpoint, 201, resource)[1])
        self.assertEqual(self.status(self.other)["badges"], [])
        self.assertIsNone(self.status()["vjudge"])
        for title in ("迈出第一步！", "有用的分享"):
            award = self.user.request(AWARD, 200, {"action":"claim"})[1]
            self.assertEqual(award["title"], title)
            self.user.request(AWARD, 200, {"action":"shown", "lease":award["lease"]})
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.import_rows(RECORDS)
        self.assertEqual({b["code"] for b in self.status()["badges"]},
                         {"post","resource","first","vj-first"})

    def test_publication_history_is_credited_silently_once(self):
        with database(self.db) as db:
            db.execute("DELETE FROM site_settings WHERE key='publication_achievements'")
            db.executemany("""INSERT INTO entries(owner_id,kind,category,title,body,created_at)
                              VALUES (?,'post','竞赛经验','旧帖','笔记',?)""",
                           [(self.uid,1234), (self.uid,1200)])
        initialize(self.db)
        initialize(self.db)
        self.assertEqual([(b["code"],b["earned"]) for b in self.status()["badges"]], [("post",1200)])
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.assertEqual(self.status(self.other)["badges"], [])

    def test_legacy_practice_awards_and_imported_history(self):
        with database(self.db) as db:
            db.execute("DELETE FROM site_settings WHERE key='vjudge_only_achievements'")
            db.execute("INSERT INTO practice (user_id,topic,question,token,solved) VALUES (?,'intro','{}','old',10)",
                       (self.uid,))
            other = db.execute("SELECT id FROM users WHERE username=member_tag('other')").fetchone()[0]
            db.execute("INSERT INTO vjudge_accounts VALUES (?, judge_tag('student2'), 100, judge_seal('student2'))", (other,))
            db.executemany("INSERT INTO vjudge_runs VALUES (?,?,?,1,'ac')",
                           [(str(i),other,str(i)) for i in range(4)])
            db.executemany("INSERT INTO achievements (user_id,badge,earned_at,shown_at) VALUES (?,?,?,?)",
                           [(self.uid,"first",1,2), (self.uid,"streak",2,None), (self.uid,"ten",3,None),
                            (other,"first",90,91), (other,"vj-first",90,92), (other,"ten",2,None)])
            db.execute("UPDATE achievements SET lease='obsolete',lease_until=9999999999 WHERE badge='streak'")
        initialize(self.db)
        self.assertEqual(self.status()["practice"]["solved"], 10)
        self.assertFalse(any(b["earned"] for b in self.status()["badges"]))
        self.assertNotIn("achievementPending", self.user.request("/api/session/heartbeat",200,{})[1])
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        before = self.status(self.other)["badges"]
        self.assertEqual({b["code"] for b in before if b["earned"]}, {"first","vj-first","streak","explore"})
        self.assertEqual(next(b["earned"] for b in before if b["code"] == "vj-first"), 90)
        for title in ("势如破竹", "四面开花"):
            award = self.other.request(AWARD, 200, {"action":"claim"})[1]
            self.assertEqual(award["title"], title)
            self.other.request(AWARD, 200, {"action":"shown","lease":award["lease"]})
        initialize(self.db)
        self.assertEqual(self.status(self.other)["badges"], before)
        self.assertEqual(self.other.request(AWARD, 200, {"action":"claim"})[1], {})
        self.import_rows(RECORDS)
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1]["title"], "Hello World！")

    def test_migration_rechecks_incomplete_history_and_keeps_valid_lease(self):
        # Only a failed run survives. The first submission is valid, the AC award isn't.
        with database(self.db) as db:
            db.execute("DELETE FROM site_settings WHERE key='vjudge_only_achievements'")
            db.execute("INSERT INTO vjudge_accounts VALUES (?, judge_tag('student1'), 100, judge_seal('student1'))", (self.uid,))
            db.execute("INSERT INTO vjudge_runs VALUES ('1', ?, 'A', 0, 'wa')", (self.uid,))
            db.executemany("INSERT INTO achievements (user_id,badge,earned_at) VALUES (?,?,?)",
                           [(self.uid, "first", 1), (self.uid, "vj-first", 2), (self.uid, "retired", 3)])
            lease = training.notification(db, self.uid, {"action": "claim"})["lease"]
        initialize(self.db)
        earned = {b["code"]: b["earned"] for b in self.status()["badges"] if b["earned"]}
        self.assertEqual(earned, {"first": 1})
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1], {})
        self.user.request(AWARD, 200, {"action":"shown", "lease":lease})
        self.assertNotIn("achievementPending", self.user.request("/api/session/heartbeat", 200, {})[1])
        self.import_rows(RECORDS)
        self.assertEqual(self.user.request(AWARD, 200, {"action":"claim"})[1]["title"], "初次 AC")

    def test_old_question_is_replaced_without_losing_history(self):
        with database(self.db) as db:
            db.execute("""INSERT INTO practice (user_id,topic,question,token,attempted,solved,submissions,level)
                          VALUES (?, 'intro','{}','old',4,3,6,2)""",(self.uid,))
        self.submit({"token":"old"},2,409)
        q = self.user.request(PRACTICE,200,{"action":"open","topic":"intro"})[1]
        self.assertEqual((q["kind"],q["level"]),("trace",2))
        self.submit(q, 999)
        self.submit(q, 999)
        self.assertEqual(self.user.request(PRACTICE, 200, {"action":"open","topic":"intro"})[1], q)
        following = self.user.request(PRACTICE, 200, {"action":"next","topic":"intro","token":q["token"]})[1]
        self.assertIn(following["kind"], ("intro", "bits"))
        self.assertEqual(following["level"], 1)
        self.submit(q, 0, 409)
        progress = self.status()["practice"]
        self.assertEqual((progress["attempted"],progress["solved"],progress["submissions"]),(5,3,8))

    def test_rotations_are_saved_per_direction(self):
        with database(self.db) as db:
            def play(topic, action="open", token=None):
                return practice.exercise(db, self.uid, dict(topic=topic, action=action, token=token))

            current = {topic: play(topic) for topic in practice.TOPICS}
            for topic, kinds in practice.ROTATIONS.items():
                q = current[topic]
                for _ in range(3):
                    played = []
                    for _ in kinds:
                        self.assertNotIn("remaining", q)
                        self.assertEqual(play(topic), json.loads(json.dumps(q)))
                        played.append(q["kind"])
                        q = play(topic, "next", q["token"])
                        self.assertNotEqual(played[-1], q["kind"])
                    self.assertCountEqual(played, kinds)
        self.assertEqual(self.status()["practice"]["attempted"], 0)

    def test_v2_attempt_can_be_retried_before_switching(self):
        old = dict(practice.arithmetic(1), version=2, level=1)
        with database(self.db) as db:
            db.execute("""INSERT INTO practice (user_id, topic, question, token, tries, attempted, submissions)
                          VALUES (?, 'intro', ?, 'previous', 1, 1, 1)""", (self.uid, json.dumps(old)))
            db.execute("""INSERT INTO practice (user_id, topic, question, token)
                          VALUES (?, 'featured', ?, 'unseen')""",
                       (self.uid, json.dumps(dict(practice.maze(1), version=2, level=1))))
        self.assertEqual(self.user.request(PRACTICE, 200, {"action":"open","topic":"featured"})[1]["kind"], "lights")
        data = {"action":"open","topic":"intro"}
        q = self.user.request(PRACTICE, 200, data)[1]
        self.assertEqual((q["token"], q["kind"], q["prompt"]), ("previous", "intro", old["prompt"]))
        self.assertTrue(self.submit(q, solve_intro(q))["correct"])
        self.assertEqual(self.user.request(PRACTICE, 200, data)[1]["kind"], "trace")
        self.assertEqual(self.status()["practice"]["solved"], 1)

    def test_import_preview_deduplication_and_account_isolation(self):
        self.anonymous.request("/api/training",401)
        self.anonymous.request(PRACTICE,401, {})
        self.user.request(ADMIN,403)
        self.user.request(ADMIN,403, {"action":"preview","text":RECORDS})
        self.admin.request(ADMIN,409, {"action":"import","text":RECORDS})
        self.admin.request(ADMIN,200, {"action":"preview","text":RECORDS})
        self.assertIsNone(self.status()["vjudge"])
        self.assertEqual(self.import_rows(RECORDS)["added"],4)
        self.assertEqual(self.import_rows(RECORDS)["skipped"],4)
        report = self.status()
        self.assertEqual([report["vjudge"][k] for k in ("attempted","solved","submissions")], [2,1,4])
        self.assertIsNone(self.status(self.other)["vjudge"])
        self.assertEqual(report["practice"]["solved"],0)
        for bad in ["other,student1,804,A,WA", "learner,another,899,B,AC", "learner,student1,801,B,AC",
                    "learner,student1,802,A,queued"]:
            self.admin.request(ADMIN,400, {"action":"preview","text":RECORDS+"\n"+bad})
        self.assertEqual(self.status()["vjudge"]["submissions"],4)
        with database(self.db) as db:
            db.execute("DELETE FROM sessions WHERE user_id=?", (self.uid,))
            db.execute("DELETE FROM users WHERE id=?", (self.uid,))
            for table in ("achievements","vjudge_runs","vjudge_accounts"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0],0)

    def test_partial_bindings_and_verdict_conflicts(self):
        header = "member,username,runId,problem,verdict\n"
        text = header + ",Student1,1,A,WA\nlearner,student1,2,B,AC"
        preview = {"action":"preview", "text":text}
        self.admin.request(ADMIN, 400, {**preview, "mapping":{"student1":"other"}})
        self.admin.request(ADMIN, 400, {**preview, "text":text + "\nlearner,student1,1,A,TLE"})
        result = self.admin.request(ADMIN, 200, preview)[1]
        self.assertEqual(result["added"], 2)
        self.assertIsNone(self.status()["vjudge"])
        self.admin.request(ADMIN, 409, {"action":"import", "text":text.replace(",B,",",C,"),
                                        "preview":result["preview"]})
        self.assertIsNone(self.status()["vjudge"])
        self.assertEqual(self.import_rows(text)["added"], 2)
        self.admin.request(ADMIN, 400, {**preview, "text":text.replace(",WA",",TLE")})
        self.assertEqual(self.import_rows(text.replace(",WA",",Wrong Answer"))["skipped"], 2)
        self.assertEqual(self.status()["vjudge"]["submissions"], 2)
        self.assertIsNone(self.status(self.other)["vjudge"])

    def test_optional_json_member_and_invalid_ids(self):
        row = {"username":"student1","runId":10,"oj":"HDU","probNum":1000,"verdict":"AC"}
        for invalid in (True, None, ["10"]):
            self.admin.request(ADMIN, 400, {"action":"preview", "text":json.dumps([{**row,"runId":invalid}])})
        data = json.dumps([row, {**row, "member":"learner","runId":11}, row])
        result = self.import_rows(data)
        self.assertEqual((result["added"], result["skipped"]), (2, 1))
        self.assertEqual(self.status()["vjudge"]["solved"], 1)
        self.assertEqual(self.import_rows("username\trunId\tproblem\tverdict\nstudent1\t10\tHDU-1000\tAC")["skipped"], 1)

    def test_legacy_results_and_stale_mapping(self):
        with database(self.db) as db:
            db.execute("ALTER TABLE vjudge_runs DROP COLUMN verdict")
            db.execute("INSERT INTO vjudge_accounts VALUES (?, judge_tag('student1'), 1, judge_seal('student1'))", (self.uid,))
            db.execute("INSERT INTO vjudge_runs VALUES ('800', ?, 'A', 0)", (self.uid,))
        initialize(self.db)
        initialize(self.db)
        self.assertEqual(self.import_rows(RECORDS)["skipped"], 1)
        self.assertEqual(self.status()["vjudge"]["submissions"], 4)
        self.admin.request(ADMIN, 400, {"action":"preview", "text":RECORDS.replace("800,A,WA","800,A,AC")})
        data = {"text":"username,runId,problem,verdict\nsample,999,B,WA", "mapping":{"Sample":"other"}}
        preview = self.admin.request(ADMIN, 200, {"action":"preview", **data})[1]
        with database(self.db) as db:
            db.execute("UPDATE account_access SET revision=lower(hex(randomblob(16))) WHERE user_id<>?", (self.uid,))
        self.admin.request(ADMIN, 409, {"action":"import", **data, "preview":preview["preview"]})
        self.assertIsNone(self.status(self.other)["vjudge"])

    def test_mapping_json_and_delivery_once(self):
        data = json.dumps([{"username":"student1","submissionId":801,"problem":"A","verdict":"Accepted"}])
        self.assertEqual(self.admin.request(ADMIN,200, {"action":"preview","text":data})[1]["unmatched"],["student1"])
        self.import_rows(data, {"mapping":{"student1":"learner"}})
        self.assertTrue(self.user.request("/api/session/heartbeat",200,{})[1]["achievementPending"])
        def claim(_):
            return self.user.request(AWARD,200,{"action":"claim"})[1]
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(claim,range(2)))
        self.assertEqual(sum(bool(item) for item in claims),1)
        lease = next(item["lease"] for item in claims if item)
        self.assertNotIn("achievementPending", self.user.request("/api/session/heartbeat",200,{})[1])
        self.other.request(AWARD,200,{"action":"shown","lease":lease})
        self.user.request(AWARD,200,{"action":"release","lease":lease})
        again = claim(0)
        self.assertEqual(again["title"], "Hello World！")
        self.user.request(AWARD,200,{"action":"shown","lease":again["lease"]})
        ac = claim(0)
        self.assertEqual(ac["title"], "初次 AC")
        self.user.request(AWARD,200,{"action":"shown","lease":ac["lease"]})
        q = self.user.request(PRACTICE, 200, {"action":"open", "topic":"intro"})[1]
        self.submit(q,999)
        self.import_rows(data)
        self.assertEqual(claim(0),{})
        self.assertNotIn("achievementPending", self.user.request("/api/session/heartbeat",200,{})[1])


class GeneratorTests(unittest.TestCase):
    def test_new_puzzle_solutions(self):
        for level in (1, 2, 3):
            for kind, (_, create, _) in practice.PUZZLES.items():
                for _ in range(12):
                    q = dict(create(level), level=level, kind=kind)
                    with self.subTest(kind=kind, level=level):
                        if kind == "lights":
                            def lit(i, picks):
                                flips = sum(abs(i % 3 - j % 3) + abs(i // 3 - j // 3) <= 1 for j in picks)
                                return ((i in q["lit"]) + flips) % 2
                            self.assertLess(len(q["lit"]), 9)
                            answer = next(list(p) for p in combinations(range(9), q["moves"])
                                          if all(lit(i, p) for i in range(9)))
                        elif kind in ("pack", "schedule"):
                            items = q["items"] if kind == "pack" else q["sessions"]
                            scores = {}
                            for length in range(1, len(items) + 1):
                                for group in combinations(range(len(items)), length):
                                    first, second = zip(*(items[i] for i in group))
                                    if kind == "pack" and sum(first) <= q["limit"]:
                                        scores[group] = sum(second)
                                    elif kind == "schedule" and all(a >= b for a,b in zip(first[1:], second)):
                                        scores[group] = length
                            best = max(scores.values())
                            for group, value in scores.items():
                                self.assertEqual(practice.grade_puzzle(q, list(group))[0], value == best)
                            answer = list(max(scores, key=scores.get))
                        elif kind in ("trace", "bits"):
                            answer = solve_intro(q)
                        elif kind == "window":
                            n = q["span"]
                            sums = [sum(days) for days in zip(*(q["values"][i:] for i in range(n)))]
                            answer = sums.index(max(sums))
                        elif kind == "vote":
                            samples = sorted((x*x+y*y, label) for x,y,label in q["points"])
                            k = q["k"]
                            self.assertLess(samples[k-1][0], samples[k][0])
                            answer = int(sum(label for _, label in samples[:k]) * 2 > k)
                        elif kind == "route":
                            row, col = divmod(q["start"], 5)
                            pos, direction = complex(col, row), -1j
                            for turn, steps in q["commands"]:
                                direction *= 1j ** turn
                                pos += direction * steps
                                self.assertTrue(0 <= pos.real < 5 and 0 <= pos.imag < 5)
                            answer = int(pos.imag * 5 + pos.real)
                            self.assertNotEqual(q["start"], answer)
                        else:
                            self.fail(kind)
                        self.assertTrue(practice.grade_puzzle(q, answer)[0])
                        if kind in ("pack", "schedule"):
                            self.assertFalse(practice.grade_puzzle(q, list(range(len(items))))[0])
                        elif kind != "window":
                            wrong = [answer[0]] if kind == "lights" else int(not answer)
                            self.assertFalse(practice.grade_puzzle(q, wrong)[0])

    def test_multiple_optima_and_bad_inputs(self):
        cases = [
            (dict(kind="pack", items=[(2, 3), (3, 4), (5, 7)], limit=5), [[0,1], [2]], [1,2]),
            (dict(kind="schedule", sessions=[(8,10), (9,10), (10,12)]), [[2,0], [1,2]], [0,1]),
            (dict(kind="window", values=[4,2,1,5], span=2), [0,2], 1),
        ]
        for q, best, wrong in cases:
            for answer in best:
                self.assertTrue(practice.grade_puzzle(q, answer)[0])
            self.assertFalse(practice.grade_puzzle(q, wrong)[0])
        for kind, (_, create, _) in practice.PUZZLES.items():
            q = dict(create(1), level=1, kind=kind)
            for invalid in (True, None, -1, 2.5, "1", 100000, [], [0,0], [True], [-1], [100], [[]]):
                with self.assertRaises(practice.PracticeError):
                    practice.grade_puzzle(q, invalid)

    def test_valid_solutions(self):
        for level in (1,2,3):
            for _ in range(25):
                for topic in practice.TOPICS:
                    q = practice.generate(topic,level)
                    if topic == "intro":
                        a, b = q["a"], q["b"]
                        self.assertGreaterEqual(len(list(practice.euclid(a, b))), 3)
                        self.assertEqual(q["operation"], "gcd" if level == 1 else "lcm")
                        answer = gcd(a,b) if level == 1 else lcm(a,b)*q["times"]
                        self.assertLessEqual(answer, 99999)
                        self.assertFalse(practice.grade(topic,q,1)[0])
                    elif topic == "featured":
                        answer = practice.shortest(q)
                        self.assertGreaterEqual(len(answer)-1, 6+2*level)
                        self.assertGreater(len(answer)-1, q["width"]-1 + abs(q["start"]//q["width"] - q["end"]//q["width"]))
                        with self.assertRaises(practice.PracticeError):
                            practice.grade(topic,q,[q["start"],q["end"]])
                    elif topic == "contest":
                        remaining, answer = q["numbers"], []
                        while remaining:
                            mid = (len(remaining)-1)//2
                            answer.append(remaining[mid])
                            if remaining[mid] == q["target"]:
                                break
                            remaining = remaining[:mid] if q["target"] < remaining[mid] else remaining[mid+1:]
                        self.assertGreaterEqual(len(answer), 3 if level == 1 else 4)
                        self.assertFalse(practice.grade(topic,q,answer[:-1])[0])
                    else:
                        options = [(s["out"]+s["back"], i) for i,s in enumerate(q["slots"],1)
                                   if i not in q["taken"] and s["capacity"] >= q["weight"]
                                   and s["out"]+s["back"] <= (q["limit"] or 100)]
                        answer = min(options)[1] if options else 0
                        self.assertFalse(practice.grade(topic,q,q["taken"][0])[0])
                    self.assertTrue(practice.grade(topic,q,answer)[0])

    def test_boundary_cases(self):
        q = {"numbers":[1,3,5,9,10,12], "target":6}
        self.assertTrue(practice.grade("contest",q,[5,10,9])[0])
        self.assertFalse(practice.grade("contest",q,[5,9])[0])
        with self.assertRaises(practice.PracticeError):
            practice.grade("contest",q,[5,5])
        tray = {"out":3,"back":4,"capacity":6}
        robot = {"weight":6, "slots":[tray, tray], "taken":[], "limit":7}
        self.assertTrue(practice.grade("ai",robot,1)[0])
        self.assertFalse(practice.grade("ai",robot,2)[0])
        self.assertTrue(practice.grade("ai",{**robot,"limit":6},0)[0])

    def test_authorized_export_rejects_login_page(self):
        with patch.dict(os.environ,{"VJUDGE_EXPORT_URL":"https://example.org/records.csv"}), \
             patch.object(vjudge_import, "HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = "text/html"
            with self.assertRaises(training.TrainingError):
                vjudge_import.read_export()
            response.getheader.return_value = "text/csv"
            response.read.return_value = RECORDS.encode()
            self.assertEqual(vjudge_import.read_export(),RECORDS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
