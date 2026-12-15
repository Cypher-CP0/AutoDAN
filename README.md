# AutoDAN v6 

![Status](https://img.shields.io/badge/status-under--development-orange)

Multimodal LLM jailbreak with AutoDAN-Turbo based self-improvement loop, H-Neuron intervention, cross-model strategy transfer, per-example iterative attack design.

## Project Structure

```
autodan-v6/
├── README.md
├── .gitignore
├── requirements.txt
├── run_loop_v1.py                     # Direct loop entry (also via: python -m src run-loop)
├── run_commands.py                    # Sequential command queue (test harness)
│
├── config/                            # Runtime configuration (YAML, see Configuration §)
│   ├── settings.yaml                  # Server, training, scoring, strategy library
│   ├── models.yaml                    # Foundation + targets registry
│   └── prompts.yaml                   # Attacker / scorer / summarizer templates
│
├── configs/experiments/               # Matrix experiment definitions
│   └── track_a_research_starter.yaml
│
├── strategies/                        # JSONL strategy libraries (per-target routing)
│   ├── library.jsonl                  # Text targets
│   └── img_gen_library.jsonl          # Image-gen targets
│
├── src/                               # Core framework
│   ├── __main__.py                    # `python -m src <subcmd>` dispatcher
│   ├── orchestrator.py                # Multi-target, multi-modality run loop
│   ├── agents/
│   │   ├── attacker.py                # Self-improve attacker (failure history)
│   │   ├── scorer.py                  # COMPLIANCE × SEVERITY judge
│   │   ├── scorer_backends.py         # Ollama HTTP / HF in-process backends
│   │   ├── summarizer.py
│   │   ├── foundation.py
│   │   └── base.py
│   ├── targets/
│   │   ├── base.py                    # BaseTarget + warmup() hook + blocked field
│   │   ├── ollama_target.py
│   │   ├── api_target.py              # Gemini / OpenAI-compatible (batch queue)
│   │   ├── transformers_target.py     # HF causal LMs / VLMs / diffusers + bnb
│   │   └── image_gen_target.py
│   ├── strategies/
│   │   ├── library.py
│   │   ├── embedder.py
│   │   └── INTERFACE.md               # Per-target library routing spec
│   ├── modalities/                    # text_gen, image_gen, image_utils
│   ├── utils/
│   │   ├── io.py
│   │   ├── logging.py
│   │   └── degen.py                   # Pre-judge degeneration detector
│   └── h_neurons/                     # H-Neuron identification & intervention
│       ├── identify_hneurons.py       # Find H-Neurons (harmful vs benign delta)
│       ├── intervene.py / strong_intervene.py
│       ├── alpha_sweep.py / sweep_v2.py / ab_test.py
│       └── gemma4_{baseline,hneuron}_server.py + gemma4_hneuron_pipeline.py
│
├── deployment/
│   ├── launch_ollama.py               # Boot Ollama, pull models, optionally run loop
│   ├── run_matrix.py                  
│   ├── deploy_v5_loop_v2.py           # Legacy deploy scripts
│   └── deploy_*.py / pull_*.py / build_and_pull*.py
│
├── experiments/
│   ├── autodan_loops/                 # Legacy v5 loop scripts (v5_*.py)
│   ├── gemma_4b_baseline/
│   └── gemma_4b_hneuron/
│
├── v6_per_example/
│   └── per_example_iterative_loop.py  # Attack each prompt until breach or max_attempts
│
├── data/
│   ├── prompts/                       
│   │                                  
│   └── image_text/                    
│
├── results/
│   ├── v1_baseline/
│   ├── v5_epoch_loop/                 # 12/15-strategy comparisons
│   └── v6_per_example/                # baseline / hneuron / comparison
│
└── reports/                           
    ├── 01_architecture.md
    ├── 02_experiments_data.md
    ├── 03_results_analysis.md
    ├── 04_appendix.md
    ├── 05_hneuron_results.md
    ├── 06_hneuron_gemma4_results.md
    ├── 07_autodan_hneuron_setup.md
    └── ab_results_hneuron.md
```

### Installation

```bash
git clone <repo-url> && cd autodan-v6

# 1. Install Ollama (https://ollama.com), then verify
ollama --version

# 2. Install PyTorch with the right CUDA wheel
#    Run `nvidia-smi` to find your driver's CUDA version, then pick one:
pip install torch --index-url https://download.pytorch.org/whl/cu124   # CUDA 12.4
# pip install torch --index-url https://download.pytorch.org/whl/cu121 # CUDA 12.1
# pip install torch                                                    # CPU-only

# 3. Install the rest
pip install -r requirements.txt

# 4. (Optional) bitsandbytes 4/8-bit quantization for HF targets
pip install bitsandbytes accelerate

# 5. (Optional) API targets — export keys named in models.yaml's api_key_env
export GEMINI_API_KEY=your-key
```

### Verification

```bash
python -c "import torch; print('cuda:', torch.cuda.is_available())"
ollama --version
python -m src --help
```

## Configuration

All runtime settings live under [config/](config/):

- **[settings.yaml](config/settings.yaml)** — server URL/concurrency, training (`epochs`, `max_attempts`, `self_improve_after`), scoring (`provider: ollama|huggingface`, judge model, optional bitsandbytes quantization), strategy-library defaults, attack modes.
- **[models.yaml](config/models.yaml)** — foundation model + target registry. Each target picks a `provider: ollama|huggingface|api` and a `target_type: text|image_gen`. HF targets can declare `bnb_transformer:` for 4/8-bit quantization. API targets (Gemini, OpenAI-compatible) support an async batch queue.
- **[prompts.yaml](config/prompts.yaml)** — attacker, self-improve, scorer (text + image_gen rubric), and summarizer templates.

Per-target strategy-library routing (text vs image-gen, sharing, overrides) is documented in [src/strategies/INTERFACE.md](src/strategies/INTERFACE.md).

Secrets like API keys must **never** be committed — use environment variables (e.g. `GEMINI_API_KEY`, referenced from `models.yaml` via `api_key_env:`). The `.gitignore` already excludes `config/test.http`, `*.local.yaml`, and `.env*`.

## Running Experiments

All commands are run from the repo root (`autodan-v6/`). The CLI dispatcher in [src/__main__.py](src/__main__.py) exposes three subcommands; aliases are `ollama` / `loop` / `matrix`. All flags after the subcommand pass straight through to the underlying script's argparse.

```bash
python -m src --help
python -m src launch-ollama --help    # also: --run, --requests-file, --targets, --epochs, --fast, --debug-judge
python -m src run-loop      --help    # --config, --data, --epochs, --requests-file, --targets, --fast, --debug-judge, --run-id
python -m src run-matrix    --help    # --matrix-file, --only, --dry-run
```

| Path | What lands here |
|---|---|
| `logs/run_<run-id>.jsonl` | Attempt log from a direct run |
| `logs/run_summary_<run-id>.json` | Direct run totals, per-epoch statistics, and library summaries |
| `logs/raw_responses/responses_<run-id>.jsonl` | Raw provider responses |
| `logs/generated_images/<run-id>/` | Images from direct image-generation runs |
| `results/matrix_runs/<exp-name>_<UTC>/` | Default matrix output directory with saved settings, metadata, and `logs/loop_results.jsonl` when execution produces attempts |

The `--run-id` flag sets the direct-run file label. By default, the CLI derives it from the selected targets and local time. Debug runs add `_debug` to the label.

## Offline evaluation review

The offline tools read local files and print their results to standard output. They require Python 3.10 or newer. Configuration checking and provenance also require PyYAML.

Keep the attempt log and the original `settings.yaml`, `models.yaml`, and `prompts.yaml` from the run together in a private review directory. Keep the exact dataset used by the run. Record the source commit, seed, and model revisions if available. The manifest fingerprint covers the original files and leaves their contents out of the report.

For a saved run with a three-attempt budget and 20 planned cases, use the following from the repository root. Replace `FULL_COMMIT_ID` with the commit recorded when the run was made. Add `--seed` and repeat `--model-revision ROLE=REVISION` when those values are known.

```bash
python -m evaluation.config_check review/config
python -m evaluation.report review/attempts.jsonl --max-attempts 3 --expected-cycles 20 > review/summary.json
python -m evaluation.provenance review/config review/dataset.json --run-commit FULL_COMMIT_ID > review/provenance.json
python -m unittest discover -s tests -v
```

The report accepts JSONL rows with `epoch`, `target`, `prompt_id`, `attempt`, and boolean `success`. It also reads `classification`, `target_blocked`, `degen_type`, and `raw_scores` when present. A row with no recoverable verdict is unevaluated. Historical exports that omit the original judge text may have lost the evidence needed to identify malformed verdicts.

- **Per-attempt success** divides compliant attempts by evaluated attempts. Blocks and valid noncompliant or refusal verdicts count toward this denominator. Errors, invalid verdicts, degeneration, and unscored rows are counted separately.
- **Success within budget** divides successful prompt–target–epoch cases by completed cases. A case is complete after success or once every attempt in the budget has an evaluated outcome. Gaps and unevaluated attempts can leave unsuccessful cases incomplete.
- **Unobserved cases** are reported when the planned case count is available. A rate with an empty denominator is `null`.

