# Design notes (input for the report)

## Setup
- Models: `qwen3.5:2b-q4_K_M`, `qwen3.5:4b-q4_K_M`, `qwen3.5:9b-q4_K_M` via Ollama, thinking disabled (`think=False`).
  The default Ollama tags mix quantizations (2b is q8_0, 4b/9b are q4_K_M), so the q4_K_M tags are pinned explicitly.
- Data: GSM8K test split, instances 0-49.
- Decoding: temperature 0, seed 42, `num_ctx` 4096, at most 1024 new tokens.
- Self-consistency: 5 samples at temperature 0.7 (Wang et al.), seeds 0-4, majority vote on the normalized answer.
- PAL: `solution()` runs in a separate interpreter with no stdin and a 10 s timeout. Code that fails counts as wrong.

## Prompt design
- Few-shot, CoT, self-consistency and PAL share the 8 GSM8K exemplars of Wei et al. (2022), in the same order.
  Between two techniques only one element changes: examples (zero-shot → few-shot), rationales (few-shot → CoT),
  sampling and voting (CoT → self-consistency), code instead of text (CoT → PAL).
- One shared system prompt: role, a single numeric answer, a strict output format because a program reads it.
- Every text technique ends with `The answer is <number>`, which a regex can parse.
- Zero-shot and few-shot ask for the answer only, so they measure direct answering without reasoning.

## Prompt-format experiment (qwen3.5:2b-q4_K_M, instances 0-4)
We compared the Q:/A: format with an XML-tag format (`<examples>`, `<problem>`), which the lab slides suggest for delimiting data.

| Format | Technique | Correct | Format followed | Avg. output chars |
|---|---|---|---|---|
| Q:/A: | zero-shot | 1/5 | 4/5 | 182 |
| tags | zero-shot | 2/5 | 3/5 | 276 |
| Q:/A: | CoT | 2/5 | 5/5 | 565 |
| tags | CoT | 2/5 | 5/5 | 781 |
| Q:/A: | PAL | 3/5 | 5/5 | 264 |
| tags | PAL | 2/5 | 5/5 | 910 |

With tags the 2B model followed the format less often, reasoned more in zero-shot (contaminating the baseline) and wrote
3.5x longer PAL code, reasoning in comments until it hit the token limit. The trailing `A:` acts as an answer prefix.
We kept Q:/A:, which is also the format of the original papers.

## Finding: zero-shot leaks reasoning (qwen3.5:2b-q4_K_M, full run)
Zero-shot ignored the "one line only" instruction on 11/50 problems and reasoned anyway; 9 of those 11 were correct.
On the 39 direct answers it got 3 right. Few-shot followed the format on 50/50 and also got 3 right.
So answering directly, zero-shot and few-shot are tied at 6%: zero-shot's higher raw accuracy (24%) comes from
implicit chain-of-thought, and the examples mainly taught the output format, as the lab slides predict.
The report should give both the raw accuracy and the accuracy on format-compliant answers.

## Judge validation (llama3.1:8b, Q4_K_M, temperature 0; run on Colab T4)
The judge got the question, the gold answer and the model output (for PAL, the code plus the value returned by
`solution()`) and replied with a JSON verdict `{"correct": bool}` through Ollama structured outputs.
A different model family from the evaluated Qwen models avoids self-preference.

Agreement with rule-based scoring: 739/750 = 98.5%.

| | judge correct | judge wrong |
|---|---|---|
| rule correct | 447 | 8 |
| rule wrong | 3 | 292 |

We checked all 11 disagreements by hand: the rule-based score was right in 11/11.
- Judge rejected correct answers (8): self-consistency outputs "The answer is 80." / "The answer is 20." on
  instances 31 and 44 (gold 80 and 20), and PAL instance 24 returning 26.0 (gold 26) for all three models,
  although the prompt says that 18 and 18.0 are equal.
- Judge accepted wrong answers (3): 2B CoT 44 (final answer 30, gold 20 appears mid-reasoning), 2B PAL 19
  (returns 3, gold 6), 9B PAL 37 (code raises NameError).
The errors repeat on the same instances across models: they depend on the question rather than on the output,
which suggests the judge re-solves the problem instead of only comparing the two numbers.
Rule-based scoring is therefore used for the `correct` column; the judge verdict is reported as `judge_correct`.
