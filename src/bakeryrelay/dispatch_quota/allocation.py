"""名额受限下的候选选择。

名额是 0/1 约束：一个站点至多占用一个核验名额。候选的价值融合匹配程度
（召回相关性）与可送出的箱数（相对批单总箱数的整包占比），在名额装不下
全部站点时用背包在两者之间取平衡，而不是只按相关性截断。
"""

# 价值权重：匹配程度与可送箱数。两者量纲不同，先各自归一到 [0,1] 再加权。
RELEVANCE_WEIGHT = 0.45
BOX_WEIGHT = 0.55
# 浮点价值放大成整数，避免背包比较受浮点误差影响，保证结果可复算。
VALUE_SCALE = 1_000_000


def combined_value(relevance, fit_boxes, total_boxes):
    box_share = fit_boxes / max(1, total_boxes)
    raw = RELEVANCE_WEIGHT*relevance + BOX_WEIGHT*box_share
    value = round(raw*VALUE_SCALE)
    return value, {'relevance_weight': RELEVANCE_WEIGHT, 'box_weight': BOX_WEIGHT,
                   'box_share': round(box_share, 6), 'combined_value': value}


def _better(trial, incumbent):
    trial_value, trial_boxes, _ = trial
    best_value, best_boxes, _ = incumbent
    if (trial_value, trial_boxes) != (best_value, best_boxes):
        return (trial_value, trial_boxes) > (best_value, best_boxes)
    # 价值与箱数都并列时，选择标识字典序更小、更稳定的集合。
    return sorted(trial[2]) < sorted(incumbent[2])


def choose(candidates, capacity, total_boxes):
    """在 ``capacity`` 个名额内挑选站点集合。

    ``candidates`` 为 ``(key, relevance, fit_boxes)`` 序列，每个站点占一个名额。
    返回入选标识集合与逐站点价值证据。背包先最大化融合价值，价值并列时偏向
    能多收整箱的站点，再并列用入选标识字典序保证确定性。
    """
    items = tuple(sorted(((key, rel, boxes) for key, rel, boxes in candidates),
                         key=lambda item: item[0]))
    values = {}
    details = {}
    for key, rel, boxes in items:
        values[key], details[key] = combined_value(rel, boxes, total_boxes)
    width = min(capacity, len(items))
    # 每个容量槽记录 (融合价值, 可送箱数, 入选标识集合)。
    dp = [[(0, 0, frozenset()) for _ in range(width+1)]]
    for key, _rel, boxes in items:
        prev = dp[-1]
        row = list(prev)
        value = values[key]
        for used in range(1, width+1):
            base_value, base_boxes, base_keys = prev[used-1]
            trial = (base_value+value, base_boxes+boxes, base_keys | {key})
            if _better(trial, row[used]):
                row[used] = trial
        dp.append(row)
    chosen_value, chosen_boxes, chosen = dp[-1][width]
    return chosen, {'value_table': details, 'slots_used': len(chosen),
                    'slots_available': width, 'chosen_value': chosen_value,
                    'deliverable_boxes': chosen_boxes}
