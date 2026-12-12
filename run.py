"""Run every prompting technique on every model over GSM8K test[0:50].

Each generation is appended to results/raw.jsonl as soon as it finishes, so an
interrupted run resumes where it stopped. Ollama serves the models; set
OLLAMA_HOST to use a remote server (e.g. Colab).

Usage:
    python run.py                                  # all models, all techniques
    python run.py --models qwen3.5:2b --n 5        # quick smoke test
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import ollama
from datasets import load_dataset

# Explicit tags: the default 2b tag is q8_0 while 4b/9b are q4_K_M, and the
# assignment requires the same quantization for every size.
MODELS = ["qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "qwen3.5:9b-q4_K_M"]
TECHNIQUES = ["zero-shot", "few-shot", "cot", "self-consistency", "pal"]
SEED = 42
SC_SAMPLES, SC_TEMPERATURE = 5, 0.7
MAX_TOKENS = 1024  # cap so a looping generation cannot run forever
NUM_CTX = 4096  # fixed so every machine uses the same context window
OUT = Path("results/raw.jsonl")


def load_prompts(path="prompts.md"):
    """Split prompts.md into {section name: prompt text} on '# ' headers."""
    prompts, name = {}, None
    for line in Path(path).read_text().splitlines():
        if line.startswith("# "):
            name = line[2:].replace("(optional)", "").strip()
            prompts[name] = []
        elif name:
            prompts[name].append(line)
    return {k: "\n".join(v).strip() for k, v in prompts.items()}


def generate(model, system, user, temperature=0.0, seed=SEED):
    response = ollama.chat(
        model=model,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": user}],
        think=False,  # thinking would apply CoT implicitly to every technique
        options={"temperature": temperature, "seed": seed, "num_predict": MAX_TOKENS,
                 "num_ctx": NUM_CTX},
    )
    return response.message.content


def extract_answer(text):
    """Number after the last 'The answer is', else the last number in the text."""
    matches = re.findall(r"answer is\s*\$?\s*(-?[\d,]*\.?\d+)", text, re.IGNORECASE)
    matches = matches or re.findall(r"-?[\d,]*\.?\d+", text)
    return normalize(matches[-1]) if matches else None


def normalize(number):
    """Canonical string for a number, so '18', '18.0' and '18.00' compare equal."""
    try:
        value = float(str(number).replace(",", ""))
    except ValueError:
        return None
    return str(int(value)) if value.is_integer() else str(value)


def run_pal(code, timeout=10):
    """Execute the model's solution() in a fresh interpreter; None if it fails."""
    code = re.sub(r"```(?:python)?", "", code)
    try:
        result = subprocess.run([sys.executable, "-I", "-c", code + "\nprint(solution())"],
                                capture_output=True, text=True, timeout=timeout,
                                stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return normalize(result.stdout.strip().splitlines()[-1])


def solve(model, technique, system, prompt):
    """Return (output, extra) for one instance. extra keeps the SC samples."""
    if technique == "self-consistency":
        samples = [generate(model, system, prompt, SC_TEMPERATURE, seed=i) for i in range(SC_SAMPLES)]
        votes = [a for a in map(extract_answer, samples) if a is not None]
        voted = Counter(votes).most_common(1)[0][0] if votes else None
        return f"The answer is {voted}.", {"samples": samples, "votes": votes}
    output = generate(model, system, prompt)
    if technique == "pal":
        return output, {"executed": run_pal(output)}
    return output, {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=MODELS)
    parser.add_argument("--techniques", nargs="+", default=TECHNIQUES)
    parser.add_argument("--n", type=int, default=50, help="first n test instances")
    args = parser.parse_args()

    prompts = load_prompts()
    data = load_dataset("openai/gsm8k", "main", split=f"test[:{args.n}]")
    OUT.parent.mkdir(exist_ok=True)
    done = set()
    if OUT.exists():
        done = {(r["model"], r["technique"], r["instance"]) for r in map(json.loads, OUT.open())}

    for model in args.models:
        for technique in args.techniques:
            for i, row in enumerate(data):
                if (model, technique, i) in done:
                    continue
                prompt = prompts[technique].replace("{question}", row["question"])
                output, extra = solve(model, technique, prompts["system prompt"], prompt)
                record = {"instance": i, "model": model, "technique": technique,
                          "question": row["question"],
                          "gold": row["answer"].split("####")[-1].strip().replace(",", ""),
                          "output": output, **extra}
                with OUT.open("a") as f:
                    f.write(json.dumps(record) + "\n")
                print(f"{model} {technique} {i}: gold={record['gold']} "
                      f"pred={extra.get('executed', extract_answer(output))}")


if __name__ == "__main__":
    main()
