"""Score results/raw.jsonl and write results/results.xlsx.

Rule-based scoring compares the extracted answer with the gold one numerically:
the 'The answer is N' line for text techniques, the value returned by
solution() for PAL. With --judge, an LLM judge (<= 10B parameters, served by
Ollama) also gives a verdict for every output; verdicts are cached in
results/judge.jsonl so an interrupted run resumes.

Usage:
    python evaluate.py                       # rule-based scoring only
    python evaluate.py --judge llama3.1:8b   # add the LLM-as-a-judge column
"""
import argparse
import json
from pathlib import Path

import ollama
import pandas as pd

from run import SEED, extract_answer, normalize

RAW, JUDGE_OUT, XLSX = Path("results/raw.jsonl"), Path("results/judge.jsonl"), Path("results/results.xlsx")

JUDGE_SYSTEM = ("You grade answers to grade-school math problems. You compare the final answer of a "
                "model with the gold answer and reply with JSON only.")
JUDGE_PROMPT = """<question>
{question}
</question>
<gold_answer>
{gold}
</gold_answer>
<model_output>
{output}
</model_output>

Decide whether the final answer in <model_output> is numerically equal to <gold_answer>.
Only the final answer counts, not the reasoning. Differences in formatting do not matter
(units, currency symbols, thousands separators, 18 vs 18.0). If there is no final answer,
it is not correct. Reply with JSON: {{"correct": true}} or {{"correct": false}}."""


def prediction(row):
    return row["executed"] if row["technique"] == "pal" else extract_answer(row["output"])


def judged_output(row):
    """What the judge sees: PAL code cannot be read as an answer, so add its returned value."""
    if row["technique"] == "pal":
        return f"{row['output']}\n\nValue returned by solution(): {row['executed']}"
    return row["output"]


def judge(model, row):
    response = ollama.chat(
        model=model,
        messages=[{"role": "system", "content": JUDGE_SYSTEM},
                  {"role": "user", "content": JUDGE_PROMPT.format(
                      question=row["question"], gold=row["gold"], output=judged_output(row))}],
        format={"type": "object", "properties": {"correct": {"type": "boolean"}}, "required": ["correct"]},
        options={"temperature": 0, "seed": SEED},
    )
    return json.loads(response.message.content)["correct"]


def run_judge(model, rows):
    done = set()
    if JUDGE_OUT.exists():
        done = {(r["model"], r["technique"], r["instance"]) for r in map(json.loads, JUDGE_OUT.open())}
    for row in rows:
        key = (row["model"], row["technique"], row["instance"])
        if key in done:
            continue
        verdict = {"model": key[0], "technique": key[1], "instance": key[2],
                   "judge": model, "correct": judge(model, row)}
        with JUDGE_OUT.open("a") as f:
            f.write(json.dumps(verdict) + "\n")
        print(*key, verdict["correct"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge", help="Ollama model used as judge (at most 10B parameters)")
    args = parser.parse_args()

    rows = list(map(json.loads, RAW.open()))
    if args.judge:
        run_judge(args.judge, rows)

    df = pd.DataFrame(rows)
    df["prediction"] = df.apply(prediction, axis=1)
    df["correct"] = df["prediction"] == df["gold"].map(normalize)
    columns = ["instance", "model", "technique", "output", "correct", "gold", "prediction"]
    if JUDGE_OUT.exists():
        verdicts = pd.DataFrame(map(json.loads, JUDGE_OUT.open())).rename(columns={"correct": "judge_correct"})
        df = df.merge(verdicts, on=["model", "technique", "instance"], how="left")
        columns += ["judge", "judge_correct"]
    df.sort_values(["instance", "model", "technique"])[columns].to_excel(XLSX, index=False)

    print(df.pivot_table(index="technique", columns="model", values="correct", aggfunc="mean")
          .reindex(["zero-shot", "few-shot", "cot", "self-consistency", "pal"]).round(2))
    if "judge_correct" in df:
        agreement = (df["correct"] == df["judge_correct"]).mean()
        print(f"\nJudge agreement with rule-based scoring: {agreement:.1%}")
        print(pd.crosstab(df["correct"], df["judge_correct"], rownames=["rule"], colnames=["judge"]))


if __name__ == "__main__":
    main()
