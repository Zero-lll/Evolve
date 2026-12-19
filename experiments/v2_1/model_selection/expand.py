import time

from trials import infer, model, save, tasks

m = model("large", 3072)
rows = []
start = time.process_time()
for i in range(3):
    for task, q, context, expected in tasks:
        q = ["换个说法，", "我想确认下，", "请帮我处理："][i] + q
        if task == "route":
            q, expected = [
                ("把体重记下来", {"意图": "记录"}),
                ("怎么练更好", {"意图": "建议"}),
                ("我上周练过几天", {"意图": "查询"}),
            ][i]
        if task == "extract":
            q = q.replace("四十", str(27 + i))
            expected = dict(expected, 公斤=27 + i)
        if task == "update" and i == 1:
            context = "暂无目标"
            expected = dict(操作="新增", 冲突=False)
        if task == "function" and i == 1:
            q = q.replace("深蹲", "卧推")
            expected = dict(tool="history", exercise="卧推")
        prompt = (
            "你是只读训练助手，只输出JSON，严格匹配字段，数字和布尔值不要引号。"
            + (
                "意图只能是查询、记录、建议。"
                if task == "route"
                else "操作只选更新或新增。"
                if task == "update"
                else "tool选history或plan。"
                if task == "function"
                else ""
            )
            + "格式示例："
            + str(
                {
                    k: (
                        "字符串"
                        if type(v) == str
                        else "布尔"
                        if type(v) == bool
                        else "数字"
                    )
                    for k, v in expected.items()
                }
            )
            + "。资料："
            + context
            + "。问题："
            + q
        )
        row = infer(m, prompt, 0.15, 128, True)
        hits = sum(v == row["obj"].get(k) for k, v in expected.items())
        row.update(
            task=task,
            question=q,
            context=context,
            expected=expected,
            ok=row["obj"] == expected,
            f1=2 * hits / (len(expected) + len(row["obj"])),
            cpu=time.process_time() - start,
        )
        rows.append(row)
        save("expand", rows)
m.close()
