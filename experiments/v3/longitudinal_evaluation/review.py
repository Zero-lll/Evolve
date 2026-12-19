"""Advisory review only. Existing local model, no tuning, no labels in prompts."""

import json
import time
from pathlib import Path

from llama_cpp import Llama, LlamaGrammar

root = Path(__file__).parents[1]
observations = json.loads((root / "results/P5_test.json").read_text("utf8"))["rows"]
inputs = {
    (x["uid"], x["seq"]): x["text"]
    for x in json.loads(Path(__file__).with_name("frozen.json").read_text("utf8"))
}
model = Llama(
    model_path=".venv/models/qwen.gguf",
    n_ctx=2048,
    n_threads=2,
    seed=42,
    chat_format="chatml",
    verbose=False,
)
grammar = LlamaGrammar.from_string('root ::= "yes" | "no"', verbose=False)
result = []
for x in observations[:12]:
    prompt = f"评审是否回应反馈、时间符合、没有把意愿当已完成。只答yes或no。用户：{inputs[x['uid'], x['seq']]}。回答：{x['action']} {x['minutes']}分钟 {x['why']}"
    t = time.perf_counter()
    value = model.create_chat_completion(
        messages=[dict(role="user", content=prompt)],
        temperature=0,
        max_tokens=8,
        grammar=grammar,
    )["choices"][0]["message"]["content"]
    result.append(
        dict(
            seq=x["seq"],
            review=value,
            rule=x["ok"],
            agree=(value == "yes") == x["ok"],
            seconds=time.perf_counter() - t,
        )
    )
model.close()
(root / "results/reviewer.json").write_text(json.dumps(result, indent=1), "utf8")
print(len(result), sum(x["agree"] for x in result))
