"""Independent of the deterministic answerer. Treat small local model as a noisy rater."""

from trials import OUT, infer, json, load, model, save

m = model("qwen", 2048)
questions = {
    q["id"]: q
    for p in json.loads((OUT.parent / "generalization/frozen.json").read_text("utf8"))[
        "test"
    ]
    for q in p["cases"]
}
rows = []
for row in load("final_test")["rows"][::11]:
    q = questions[row["id"]]
    request = (
        "你是审阅者。核查是否针对问题、完整且不矛盾。只返回JSON对象，pass取true或false。问题："
        + q["question"]
        + "。必要信息："
        + str(q["values"] or q["action"])
        + "。实际回答："
        + row["answer"]
    )
    result = infer(m, request, 0, 48, True)
    verdict = result["obj"].get("pass")
    rows.append(
        dict(id=row["id"], rule=row["ok"], valid=isinstance(verdict, bool), **result)
    )
    save("judge", rows)
m.close()
