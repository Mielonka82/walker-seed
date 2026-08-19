# Walker Seed

**One Python file. No predefined semantic labels. Grow one and inspect what it does.**

Walker Seed is a self-contained persistent agent runtime implemented in a single Python file. It creates its own local runtime on first launch and continues the same state across later runs.

It is designed for experiments with long-term agent state, adaptation, delayed consequences, finite internal capacity, structural succession, causal ablation, deterministic replay, and the way prior interactions alter later legal choices.

The internal runtime deliberately avoids semantic labels such as "memory", "attention", "identity", or "dream". Internal structures use neutral identifiers. Their function is meant to be discovered from behavior, history, replay, and ablation rather than from names in the source.

## Requirements

- Python 3.10+
- Standard library only
- No model weights
- No external API
- No database
- No GPU required

## Quick start

```bash
python WALKER_SEED_v1.py init
python WALKER_SEED_v1.py run --days 100
python WALKER_SEED_v1.py status
```

The first command creates a local runtime directory next to the script containing persistent state, history, checkpoints, recovery data, forks, experiments, and configuration.

## Contact / perturbation

Text can be used as a convenient way to generate a deterministic 8-dimensional input pattern:

```bash
python WALKER_SEED_v1.py contact "hello"
```

The text itself is not stored as the runtime representation.

You can also provide the vector directly:

```bash
python WALKER_SEED_v1.py contact --vector 0.2 -0.4 0.1 0.7 -0.2 0.3 0.5 -0.1
```

## Checkpoints and experiments

```bash
python WALKER_SEED_v1.py checkpoint --name before_test
python WALKER_SEED_v1.py fork branchA
python WALKER_SEED_v1.py replay --days 10
python WALKER_SEED_v1.py ablate r_0021 --days 20
```

The experimental workflow is intentionally causal: freeze a state, change or remove one element, replay comparable futures, and compare what actually changes.

## Inspect a structure

```bash
python WALKER_SEED_v1.py inspect r_0017
```

Internal identifiers are intentionally neutral. The project does not provide a semantic dictionary that tells you what each structure is supposed to represent.

## Self-test

```bash
python WALKER_SEED_v1.py selftest
```

## Typical experiment

```bash
python WALKER_SEED_v1.py init
python WALKER_SEED_v1.py run --days 250
python WALKER_SEED_v1.py status
python WALKER_SEED_v1.py checkpoint --name day250
python WALKER_SEED_v1.py contact "hello"
python WALKER_SEED_v1.py run --days 50
python WALKER_SEED_v1.py replay --days 5
```

Then inspect structures that appeared during the run and test them with targeted ablations.

## What it is useful for

Walker Seed is intended as experimental infrastructure for:

- persistent agent architectures
- long-running stateful processes
- continual adaptation
- non-database approaches to memory-like effects
- delayed feedback and recirculation
- finite-capacity internal ecologies
- structural dormancy, return, composition, and succession
- causal evaluation of internal structures
- deterministic replay and counterfactual comparison
- experiments with bounded influence over an existing legal action space

## Runtime safety boundary

The Seed runtime does not need network access, external APIs, arbitrary code execution, or filesystem access outside its own local runtime directory for normal operation. Its movement takes place inside its generated graph environment.

## Repository philosophy

The public code contains the mechanism but intentionally does not contain a semantic interpretation layer explaining which internal element "is" which cognitive concept.

The intended workflow is:

```text
run -> observe -> inspect -> fork -> ablate -> replay -> compare
```

If a structure appears to have a function, test whether removing it actually changes later state or trajectory.

## License

**Source-available. Free for personal and non-commercial use. Commercial license required.**

Individuals and noncommercial educational, research, charitable, public-interest, and government organizations may use, study, modify, experiment with, and redistribute Walker Seed under the terms in [LICENSE](LICENSE).

Companies, startups, consultancies, employers, client organizations, sole proprietorships, and other business users must obtain separate commercial rights before using the software. See [COMMERCIAL_LICENSE.md](COMMERCIAL_LICENSE.md).

Copyright (c) 2026 Sebastian Kostrzewa.
