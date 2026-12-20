"""Small, server-graded exercises. These results never enter the VJudge totals."""
from collections import deque
from math import gcd
from random import SystemRandom
import json
import secrets
from practice_puzzles import PUZZLES

rng = SystemRandom()
TOPICS = {"featured": "图搜索", "intro": "数论", "contest": "二分查找", "ai": "机械臂抓放"}
# The original four exercises keep their topic keys, including saved v2 questions.
ROTATIONS = {
    "featured": ("lights", "pack", "featured"),
    "intro": ("trace", "bits", "intro"),
    "contest": ("schedule", "window", "contest"),
    "ai": ("vote", "route", "ai"),
}


class PracticeError(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS practice (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            topic TEXT NOT NULL, question TEXT NOT NULL, token TEXT NOT NULL,
            tries INTEGER NOT NULL DEFAULT 0, passed INTEGER NOT NULL DEFAULT 0,
            attempted INTEGER NOT NULL DEFAULT 0, solved INTEGER NOT NULL DEFAULT 0,
            submissions INTEGER NOT NULL DEFAULT 0, streak INTEGER NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 1, best INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, topic)
        )
    """)


def neighbors(q, cell):
    width = q["width"]
    for other in (cell - 1, cell + 1, cell - width, cell + width):
        if 0 <= other < width * q["height"] and other not in q["walls"]:
            if abs(other // width - cell // width) + abs(other % width - cell % width) == 1:
                yield other


def shortest(q):
    paths = deque([[q["start"]]])
    seen = {q["start"]}
    while paths:
        path = paths.popleft()
        if path[-1] == q["end"]:
            return path
        for cell in neighbors(q, path[-1]):
            if cell not in seen:
                seen.add(cell)
                paths.append(path + [cell])


def maze(level):
    w, h = 5 + level, 3 + level
    while True:
        start, end = rng.randrange(h)*w, rng.randrange(h)*w + w - 1
        positions = [cell for cell in range(w*h) if cell not in (start, end)]
        q = dict(width=w, height=h, start=start, end=end,
                 walls=sorted(rng.sample(positions, (6, 9, 13)[level-1])))
        path = shortest(q)
        direct = w - 1 + abs(start//w - end//w)
        # Require an actual detour, not just a staircase towards the goal.
        if path and len(path)-1 >= max(direct + 2, 6 + 2*level):
            return {**q, "prompt": "避开障碍，从蓝点到橙点。哪条绕行路线最短？",
                    "hint": "先从橙点向外一层层数步数。经过岔路时，选剩余步数更少的一边。"}


def euclid(a, b):
    while b:
        yield a, b, a % b
        a, b = b, a % b


def arithmetic(level):
    # Reject pairs that collapse to an immediate division or a single remainder.
    while True:
        x, y = sorted(rng.sample(range(9, 29), 2), reverse=True)
        if gcd(x, y) == 1 and 3 <= len(list(euclid(x, y))) <= 5:
            break
    k = rng.randint(6, 14)
    a, b = x*k, y*k
    if level == 1:
        return dict(a=a, b=b, operation="gcd", prompt="用辗转相除法求这两个数的最大公约数。",
                    hint=f"先算 {a} 除以 {b} 的余数。把除数和余数作为下一对数，直到余数为 0。")
    times = 1 if level == 2 else rng.randint(2, 4)
    return dict(a=a, b=b, operation="lcm", times=times,
                prompt="求这两个数的最小公倍数。" if times == 1 else
                       f"两盏灯按下方周期闪烁。此刻同时亮起，第 {times} 次再次同亮是在多少秒后？",
                hint="先求最大公约数，用两数的积除以它得到最小公倍数。" +
                     ("每经过一个公倍周期，两盏灯就会同时亮一次。" if times > 1 else ""))


def probes(numbers, target):
    left, right = 0, len(numbers)-1
    while left <= right:
        mid = (left+right)//2
        yield numbers[mid]
        if numbers[mid] == target:
            break
        if numbers[mid] < target:
            left = mid+1
        else:
            right = mid-1


def search(level):
    size = (9, 12, 15)[level-1]
    numbers = sorted(rng.sample(range(1, 99), size))
    # Advanced tasks also require recognizing an unsuccessful search.
    if level == 3 and rng.choice([True, False]):
        target = rng.choice([i for i in range(numbers[0], numbers[-1]) if i not in numbers]
                            or [numbers[-1]+1])
    else:
        target = rng.choice([n for n in numbers if len(list(probes(numbers, n))) >= (3 if level == 1 else 4)])
    return dict(numbers=numbers, target=target,
                prompt=f"二分查找 {target}，依次点出每轮检查的数。",
                hint="从整个数组开始，每轮取中点，偶数个数时取左中点。去掉已查的数和不可能的一半。")


def robot(level):
    size = level + 3
    weight = rng.randint(4, 9)
    while True:
        taken = rng.sample(range(1, size+1), 1 if level == 1 else 2)
        slots = [{"capacity": rng.randint(weight-3, weight+3), "out": rng.randint(1, 9),
                  "back": rng.randint(1, 9) if level >= 2 else 0} for _ in range(size)]
        free = [s for i, s in enumerate(slots, 1) if i not in taken]
        fits = [s for s in free if s["capacity"] >= weight]
        if len(fits) < 2 or len(fits) == len(free):
            continue
        if len({s["out"] + s["back"] for s in fits}) > 1:
            break
    limit = rng.randint(7, 14) if level == 3 else None
    distance = "往返" if level >= 2 else "单程"
    budget = f"往返不能超过 {limit} 米。" if limit else ""
    return dict(slots=slots, weight=weight, taken=taken, limit=limit,
                prompt=f"搬运 {weight} kg。{budget}选承重足够且{distance}最短的空托盘。",
                hint="先剔除已占用或承重不足的托盘。" +
                     ("把去程与回程相加后再比较。" if level >= 2 else "再按距离从小到大比较。") +
                     ("超过里程上限也不能选。" if limit else ""))


def generate(topic, level):
    return {"featured": maze, "intro": arithmetic, "contest": search, "ai": robot}[topic](level)


def next_question(topic, level, saved):
    """Shuffle without replacement, including across the boundary between rounds."""
    kinds = ROTATIONS[topic]
    remaining = saved.get("remaining", [])
    if remaining:
        kind = rng.choice(remaining)
    else:
        previous = saved.get("kind")
        remaining = kinds
        kind = rng.choice([k for k in kinds if k != previous]) if previous else kinds[0]
    problem = generate(topic, level) if kind == topic else PUZZLES[kind][1](level)
    return dict(problem, kind=kind, level=level, version=3,
                remaining=[k for k in remaining if k != kind])


def grade_puzzle(q, answer):
    kind = q["kind"]
    if kind in ("lights", "pack", "schedule"):
        size = 9 if kind == "lights" else len(q["items"] if kind == "pack" else q["sessions"])
        if (not isinstance(answer, list) or not 1 <= len(answer) <= size
                or any(type(i) is not int or not 0 <= i < size for i in answer)
                or len(set(answer)) != len(answer)):
            raise PracticeError("请选择有效且不重复的选项。")
    else:
        if type(answer) is not int or not 0 <= answer <= 99999:
            raise PracticeError("请提交有效的整数。")
        if ((kind == "bits" and answer >= 2**q["width"])
                or (kind == "window" and answer + q["span"] > len(q["values"]))
                or (kind == "vote" and answer > 1) or (kind == "route" and answer >= 25)):
            raise PracticeError("答案不在题目范围内。")
    return PUZZLES[kind][2](q, answer)


def grade_search(q, answer):
    numbers = q["numbers"]
    if (not isinstance(answer, list) or not 1 <= len(answer) <= len(numbers)
            or any(type(n) is not int or n not in numbers for n in answer) or len(set(answer)) != len(answer)):
        raise PracticeError("请依次选择数组中的数，每个数只能选一次。")
    trail = list(probes(numbers, q["target"]))
    for step, (actual, expected) in enumerate(zip(answer, trail), 1):
        if actual != expected:
            message = "先从整个数组取中点。" if step == 1 else (
                f"上次检查的是 {trail[step-2]}，缩小区间后重新取中点。")
            return False, f"第 {step} 步选了 {actual}。{message}偶数个数取左中点。"
    if len(answer) < len(trail):
        return False, "已选顺序正确，但区间中还有候选数，请继续检查。"
    if len(answer) > len(trail):
        return False, f"第 {len(trail)} 步就可以结束查找了，撤回后面的步骤。"
    reason = "找到目标" if answer[-1] == q["target"] else "区间为空，目标不存在"
    return True, " → ".join(map(str, trail)) + f"。{reason}。"


def grade_robot(q, answer):
    if not 0 <= answer <= len(q["slots"]):
        raise PracticeError("请选择托盘或停止。")
    options = []
    for i, slot in enumerate(q["slots"], 1):
        cost = slot["out"] + slot["back"]
        if i in q["taken"]:
            reason = "已经有物品。"
        elif slot["capacity"] < q["weight"]:
            reason = f"最多承重 {slot['capacity']} kg，无法承载 {q['weight']} kg。"
        elif q["limit"] and cost > q["limit"]:
            reason = f"往返需要 {cost} 米，超出里程上限。"
        else:
            options.append((cost, i))
            continue
        if i == answer:
            return False, f"{i} 号托盘{reason}"
    if not options:
        return True, "没有符合所有条件的托盘，应当停止抓取。"
    cost, best = min(options)
    if answer == best:
        return True, f"{best} 号托盘满足所有条件，最短路程为 {cost} 米。"
    if not answer:
        return False, "还有符合全部条件的空托盘，检查一下承重和距离。"
    return False, "这个位置能放下。再比较路程，如果相同就选编号较小的。"


def grade(topic, q, answer):
    if q.get("kind") in PUZZLES:
        return grade_puzzle(q, answer)
    if topic == "featured":
        if (not isinstance(answer, list) or not 2 <= len(answer) <= q["width"] * q["height"]
                or any(type(c) is not int for c in answer) or len(set(answer)) != len(answer)
                or answer[0] != q["start"] or answer[-1] != q["end"]
                or any(b not in neighbors(q, a) for a, b in zip(answer, answer[1:]))):
            raise PracticeError("请从起点逐格走到终点，避开障碍。")
        best = len(shortest(q)) - 1
        if len(answer) - 1 != best:
            return False, f"你走了 {len(answer)-1} 步。试着少走 {len(answer)-1-best} 步，再走一次。"
        return True, f"只用了 {best} 步！广度优先搜索逐层扩展，第一次到达终点就是最短距离。"

    if topic == "contest":
        return grade_search(q, answer)
    if type(answer) is not int or not 0 <= answer <= 99999:
        raise PracticeError("请填写有效的整数。")
    if topic == "intro":
        a, b = q["a"], q["b"]
        if q["operation"] == "lcm":
            period = a*b // gcd(a, b)
            times = q["times"]
            if answer == period*times:
                extra = f" 再乘 {times} 得 {answer} 秒。" if times > 1 else ""
                return True, f"最大公约数是 {gcd(a,b)}，最小公倍数是 {a} × {b} ÷ {gcd(a,b)} = {period}。" + extra
            if not answer or answer % a or answer % b:
                return False, "结果必须同时是两个数的正倍数。试着先求它们的最大公约数。"
            if answer == period:
                return False, f"你得到了第一次再次同亮的时间，还需要算到第 {times} 次。"
            return False, "它是公倍数，再核对一下最小公倍数和所需的周期数。"
        if answer != gcd(a, b):
            if not answer:
                return False, "两个正整数的最大公约数一定大于零。"
            if answer > b:
                return False, f"公约数不能大于较小的数 {b}。试着从 {b} 的因数里找。"
            for number in (a, b):
                if number % answer:
                    return False, f"{number} 除以 {answer} 还余 {number % answer}。公约数要能整除两个数。"
            return False, f"{answer} 确实是公约数。把两个数都除以它，商还能同时被更大的数整除。"
        steps = [f"{x} ÷ {y} 余 {r}" for x, y, r in euclid(a, b)]
        return True, "，".join(steps) + f"。最大公约数是 {answer}。"
    return grade_robot(q, answer)


def exercise(db, user_id, value):
    topic, action = value.get("topic"), value.get("action")
    if not isinstance(topic, str) or topic not in TOPICS or action not in ("open", "next", "answer"):
        raise PracticeError("请选择学习方向和操作。")
    key = (user_id, topic)
    row = db.execute("SELECT * FROM practice WHERE user_id=? AND topic=?", key).fetchone()
    saved = json.loads(row["question"]) if row else {}
    current = saved.get("version") in (2, 3)
    if action != "open" and (not current or row["token"] != value.get("token")):
        raise PracticeError("题目已更新，请重新载入。", 409)
    if action == "answer":
        if row["passed"]:
            raise PracticeError("已经通过这道题，请继续练习。", 409)
        correct, feedback = grade(topic, saved, value.get("answer"))
        streak = row["streak"] + 1 if correct and not row["tries"] else 0
        level = row["level"]
        if streak and streak % 2 == 0:
            level = min(level + 1, 3)
        elif not correct and row["tries"] == 1:
            level = max(level - 1, 1)
        db.execute("""
            UPDATE practice SET attempted=attempted+(tries=0), solved=solved+?,
                submissions=submissions+1, tries=tries+1, passed=?, streak=?, level=?, best=max(best,?)
            WHERE user_id=? AND topic=?
        """, (correct, correct, streak, level, streak, *key))
        return {"correct": correct, "feedback": feedback, "level": level, "streak": streak}

    # Retain a v2 problem if the member has already attempted it and can still retry.
    untouched = saved.get("version") == 2 and not row["tries"]
    if not current or untouched or action == "next" or row["passed"]:
        level = row["level"] if row else 1
        q = next_question(topic, level, saved)
        token = secrets.token_urlsafe(14)
        db.execute("""
            INSERT INTO practice (user_id,topic,question,token) VALUES (?,?,?,?)
            ON CONFLICT(user_id,topic) DO UPDATE SET question=excluded.question, token=excluded.token,
                tries=0, passed=0
        """, (*key, json.dumps(q, ensure_ascii=False), token))
    else:
        q, token, level = saved, row["token"], saved["level"]
    q.pop("remaining", None)
    kind = q.get("kind", topic)
    label = TOPICS[topic] if kind == topic else PUZZLES[kind][0]
    return {**q, "kind": kind, "token": token, "topic": label, "level": level, "streak": row["streak"] if row else 0}
