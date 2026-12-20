"""Interactive homepage questions. Only public problem data is sent to the browser."""
from itertools import combinations
from random import SystemRandom

rng = SystemRandom()


def toggle(lights, cells):
    lit = set(lights)
    for i in cells:
        y, x = divmod(i, 3)
        lit.symmetric_difference_update(j for j in range(9) if abs(j // 3 - y) + abs(j % 3 - x) <= 1)
    return sorted(lit)


def lights(level):
    moves = level * 2
    # Work backwards from a lit board. Every switch is its own inverse.
    lit = toggle(range(9), rng.sample(range(9), moves))
    return dict(lit=lit, moves=moves, prompt=f"最多按 {moves} 次，能把 9 盏灯全部点亮吗？",
                hint="先假设第一排要按哪些灯。从第二排开始，只按上方没亮的灯。若最后一排没全亮，换个开局。")


def check_lights(q, picks):
    left = 9 - len(toggle(q["lit"], picks))
    if left:
        return False, f"还差 {left} 盏灯。再按已选的开关能撤销这一步。"
    if len(picks) > q["moves"]:
        return False, f"全部亮了！再试试把开关数减到 {q['moves']} 个。"
    return True, f"用了 {len(picks)} 个开关。按同一位置两次会抵消，所以只需考虑每个开关按不按。"


def packs(items, limit):
    for count in range(1, len(items) + 1):
        for group in combinations(items, count):
            if sum(weight for weight, _ in group) <= limit:
                yield sum(points for _, points in group)


def pack(level):
    size = 3 + level
    items = rng.sample([(weight, points) for weight in range(2, 7) for points in range(3, 13)], size)
    limit = sum(w for w, _ in items) // 2
    return dict(items=items, limit=limit, prompt=f"考察队的背包限重 {limit} kg。带哪些物资能拿到最高总分？",
                hint="先试几个轻物品的组合，再比较它们能否替代一件重物品。每件只能带一次。")


def check_pack(q, picks):
    weight = sum(q["items"][i][0] for i in picks)
    score = sum(q["items"][i][1] for i in picks)
    if weight > q["limit"]:
        return False, f"超重 {weight - q['limit']} kg。试着把一件重物换成轻物。"
    gap = max(packs(q["items"], q["limit"])) - score
    if gap:
        return False, f"重量合规，距离最高分还差 {gap} 分。可以同时替换多件物资。"
    return True, f"共 {weight} kg，得到最高分 {score} 分。这就是每件物品只能选一次的 0/1 背包问题。"


def trace(level):
    seed = rng.randint(2, 7)
    values = rng.sample(range(1, 10), level + 2)
    body = {
        1: "    x += n % 3",
        2: "    x = (x * 2 + n) % 13",
        3: "    if n % 2 == 0:\n        x += n\n    else:\n        x //= 2",
    }[level]
    return dict(seed=seed, values=values, code=f"x = {seed}\nfor n in {values}:\n{body}\nprint(x)",
                prompt="读一遍这段 Python 程序，最后会输出几？",
                hint={1: "% 是取余。每一轮把 n 除以 3 的余数加到 x 上。",
                      2: "每轮先乘 2 再加 n，保留除以 13 的余数，下一轮用这个余数继续。",
                      3: "看 n 的奇偶。遇到奇数时，把当前的 x 除以 2 并向下取整。"}[level])


def check_trace(q, answer):
    steps = [q["seed"]]
    for n in q["values"]:
        x = steps[-1]
        if q["level"] == 1:
            x += n % 3
        elif q["level"] == 2:
            x = (x * 2 + n) % 13
        else:
            x = x + n if n % 2 == 0 else x // 2
        steps.append(x)
    if answer != steps[-1]:
        return False, f"第一轮结束时 x 是 {steps[1]}。从这里开始，每轮记下新值，直到循环结束。"
    return True, "变量 x 依次为 " + " → ".join(map(str, steps)) + "。"


def bits(level):
    width = (5, 6, 8)[level - 1]
    mask = 0 if level == 1 else rng.randint(1, 2**width - 1)
    goal = rng.choice([x for x in range(1, 2**width) if (x ^ mask).bit_count() >= 2])
    return dict(width=width, mask=mask, goal=goal,
                prompt=f"拨动开关，用二进制拼出十进制数 {goal}。" if not mask else
                       f"拨出一个数，让它与 {mask} 按位异或后得到 {goal}。",
                hint="从最大的位权开始，目标值够减就把这一位置 1，再看下一位。" if not mask else
                     f"异或可以逆推。把 {goal} 写成二进制，再把 {mask} 中为 1 的对应位翻转。")


def check_bits(q, answer):
    value = answer ^ q["mask"]
    diff = value ^ q["goal"]
    if diff:
        bit = (diff & -diff).bit_length()
        return False, f"当前结果是 {value}。从右往左数，第 {bit} 位需要调整。"
    expression = f"{answer} 异或 {q['mask']}" if q["mask"] else " + ".join(
        str(1 << i) for i in reversed(range(q["width"])) if answer & (1 << i))
    return True, f"{expression} = {value}。"


def schedule(level):
    # Guarantee at least two conflicting choices and at least two compatible ones.
    slots = [(start, end) for start in range(8, 18) for end in range(start+1, min(start+5, 19))]
    while True:
        sessions = sorted(rng.sample(slots, level+3))
        if 1 < most_sessions(sessions) < len(sessions)-1:
            return dict(sessions=sessions, prompt="分享会时间不能重叠。选出能完整听完的最多场次。",
                        hint="先选结束最早的一场，划掉和它重叠的场次，再重复这个选择。")


def most_sessions(sessions):
    end = count = 0
    for a, b in sorted(sessions, key=lambda s: s[1]):
        if a >= end:
            count += 1
            end = b
    return count


def check_schedule(q, picks):
    selected = sorted(q["sessions"][i] for i in picks)
    for (_, end), (start, _) in zip(selected, selected[1:]):
        if start < end:
            return False, f"{start} 点开场时，上一场要到 {end} 点才结束。请调整冲突的场次。"
    if len(picks) < most_sessions(q["sessions"]):
        return False, "时间没有冲突，但还能多听。换一场结束得更早的试试。"
    return True, f"最多能听 {len(picks)} 场。每次选最早结束的可行场次，给后面留下的时间最多。"


def window(level):
    span = level + 1
    values = [rng.randint(1, 9) for _ in range(5 + level)]
    return dict(span=span, values=values, prompt=f"连续 {span} 天的解题总数最多，从哪一天开始？",
                hint="起点右移一天，从上一段总数里减去离开的那天，再加上新进入的那天。")


def check_window(q, start):
    span, values = q["span"], q["values"]
    best = max(sum(values[i:i + span]) for i in range(len(values)-span+1))
    picked = values[start:start + span]
    if sum(picked) < best:
        return False, f"这一段共 {sum(picked)} 题，还有总数更高的连续 {span} 天。"
    return True, " + ".join(map(str, picked)) + f" = {best} 题，已是最高总数。"


def vote(level):
    k = 2 * level + 1
    # Only the cut between the kth and (k+1)th points must be unambiguous.
    cells = [(x, y) for x in range(-3, 4) for y in range(-3, 4) if x or y]
    while True:
        points = sorted(rng.sample(cells, k + 4), key=lambda p: p[0]**2 + p[1]**2)
        if sum(v*v for v in points[k-1]) < sum(v*v for v in points[k]):
            break
    labels = [rng.randrange(2)] * (level + 1)
    labels += [1-labels[0]] * level
    rng.shuffle(labels)
    # The overall majority should not reveal the nearest neighbours' vote.
    labels += [rng.randrange(2) for _ in range(4)]
    sample = [[x, y, label] for (x, y), label in zip(points, labels)]
    rng.shuffle(sample)
    return dict(points=sample, k=k, prompt=f"离星标最近的 {k} 个样本投票，哪一类会胜出？",
                hint="星标在原点。比较每个点横、纵坐标的平方和，越小越近。只统计最近的样本。")


def check_vote(q, answer):
    nearest = sorted(q["points"], key=lambda p: p[0]**2 + p[1]**2)[:q["k"]]
    squares = sum(p[2] for p in nearest)
    circles = q["k"] - squares
    if answer != int(squares > circles):
        return False, "只看最近的样本。斜走一格比直走一格远，比直走两格近。"
    return True, f"最近的 {q['k']} 个样本中，圆点 {circles} 票、方块 {squares} 票。这是 K 近邻分类。"


DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))


def landing(start, commands):
    x, y, facing = start % 5, start // 5, 0
    for turn, distance in commands:
        facing = (facing + turn) % 4
        dx, dy = DIRECTIONS[facing]
        x, y = x + dx*distance, y + dy*distance
        if not (0 <= x < 5 and 0 <= y < 5):
            return None
    return 5*y + x


def route(level):
    while True:
        start = rng.randrange(10, 25)
        commands = [[0, rng.randint(1, 2)]]
        for _ in range(level + 1):
            commands.append([rng.choice([-1, 1]), rng.randint(1, 2)])
        if landing(start, commands) not in (None, start):
            return dict(start=start, commands=commands, prompt="机器人从箭头处面朝上出发。点出执行指令后的落点。",
                        hint="先按机器人自己的朝向转 90°，再前进。面朝下时，它的左手边是屏幕右侧。")


def check_route(q, answer):
    end = landing(q["start"], q["commands"])
    if answer != end:
        first = landing(q["start"], q["commands"][:1])
        return False, f"第一段结束在第 {first//5+1} 行、第 {first%5+1} 列。记得每次转向都相对于当前朝向。"
    return True, f"最终停在第 {end//5+1} 行、第 {end%5+1} 列。每次移动前先确定方向。"


# Label, generator, checker. Multi-select tasks accept any equally good optimum.
PUZZLES = {
    "lights": ("点亮灯阵", lights, check_lights),
    "pack": ("背包取舍", pack, check_pack),
    "trace": ("读代码", trace, check_trace),
    "bits": ("二进制", bits, check_bits),
    "schedule": ("排时间表", schedule, check_schedule),
    "window": ("滑动窗口", window, check_window),
    "vote": ("近邻投票", vote, check_vote),
    "route": ("方位推演", route, check_route),
}
