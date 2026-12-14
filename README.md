# Prompting techniques on GSM8K

LLM Lab — Neurosymbolic AI, A.A. 2026/27, Project 1.

This repository measures how zero-shot, few-shot, chain-of-thought (CoT), self-consistency (SC) and
program-aided language models (PAL) change the accuracy of Qwen3.5 2B, 4B and 9B on the first 50
problems of the GSM8K test split.

## Results

Accuracy (%) on GSM8K test[0:50], rule-based scoring:

| Technique        | Qwen3.5 2B | Qwen3.5 4B | Qwen3.5 9B |
|------------------|-----------:|-----------:|-----------:|
| Zero-shot        | 24 | 50 | 44 |
| Few-shot         |  6 | 26 | 34 |
| Chain-of-thought | 56 | 94 | 92 |
| Self-consistency | **70** | **96** | **92** |
| PAL              | 44 | 94 | 88 |

- Asking for reasoning is the largest effect at every size: CoT adds 50–68 points over few-shot.
- Self-consistency adds 14 points on 2B and almost nothing on 4B and 9B, where CoT is already above 90%.
- PAL improves the most with model size (44% → 94%).
- The LLM judge (Llama 3.1 8B) agrees with rule-based scoring on 98.5% of the 750 outputs; in all 11
  disagreements, checked by hand, the rule was right.

[NOTES.md](NOTES.md) records the design decisions, the prompt-format experiment and the judge validation.

## Repository layout

| Path | Content |
|------|---------|
| [prompts.md](prompts.md) | Shared system prompt and one prompt per technique |
| [run.py](run.py) | Runs every technique on every model; appends each output to `results/raw.jsonl` |
| [evaluate.py](evaluate.py) | Scores the outputs, optionally runs the LLM judge, writes `results/results.xlsx` |
| [NOTES.md](NOTES.md) | Design notes and findings |
| `results/raw.jsonl` | All 750 generations (3 models × 5 techniques × 50 problems) |
| `results/judge.jsonl` | The judge's verdict for each generation |
| `results/results.xlsx` | One row per instance, model and technique |

`results.xlsx` has the columns `instance`, `model`, `technique`, `output` and `correct` (rule-based
score), plus `gold`, `prediction`, `judge` and `judge_correct`.

## Experimental setup

- **Models**: `qwen3.5:2b-q4_K_M`, `qwen3.5:4b-q4_K_M`, `qwen3.5:9b-q4_K_M` served by
  [Ollama](https://ollama.com), thinking disabled. The default Ollama tags mix quantizations
  (2b is q8_0), so the q4_K_M tags are pinned to use the same quantization for every size.
- **Decoding**: temperature 0, seed 42, context 4096, at most 1024 new tokens.
- **Self-consistency**: 5 samples at temperature 0.7 (seeds 0–4); the majority answer is evaluated.
- **PAL**: the model writes `solution()`; the code runs in a separate Python interpreter with a 10 s
  timeout, and code that fails counts as wrong.
- **Exemplars**: few-shot, CoT, SC and PAL share the 8 exemplars of Wei et al. (2022), so two techniques
  differ in one element only.
- **Hardware**: 2B and 4B ran on an Apple M2 (8 GB), 9B and the judge on a Google Colab T4 GPU.

## Reproducing the results

Requirements: Python 3.10+ and Ollama.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

ollama serve &                      # or run Ollama as a service
ollama pull qwen3.5:2b-q4_K_M
ollama pull qwen3.5:4b-q4_K_M
ollama pull qwen3.5:9b-q4_K_M
```

Run the experiment and score it:

```bash
python run.py                                   # all models and techniques
python run.py --models qwen3.5:2b-q4_K_M --n 5  # quick test: one model, first 5 problems
python evaluate.py                              # rule-based scoring -> results/results.xlsx
python evaluate.py --judge llama3.1:8b          # also run the LLM-as-a-judge
```

Both scripts skip the outputs already in `results/`, so an interrupted run resumes where it stopped;
delete `results/raw.jsonl` and `results/judge.jsonl` to start from scratch. To use a remote Ollama
server, such as one on Colab, set `OLLAMA_HOST`.

Running time: on an Apple M2 with 8 GB the 2B model took about 2 hours and the 4B model about 4; the
9B model and the 8B judge do not fit well in 8 GB, so we ran them on a free Colab T4 GPU (about an hour
for the 9B run).

## References

- J. Wei et al. *Chain-of-Thought Prompting Elicits Reasoning in Large Language Models*. NeurIPS 2022.
- X. Wang et al. *Self-Consistency Improves Chain of Thought Reasoning in Language Models*. ICLR 2023.
- L. Gao et al. *PAL: Program-aided Language Models*. ICML 2023.
- K. Cobbe et al. *Training Verifiers to Solve Math Word Problems*. 2021 (GSM8K).
