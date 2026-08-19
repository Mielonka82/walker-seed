# Quick experiment

```bash
python WALKER_SEED_v1.py init
python WALKER_SEED_v1.py run --days 100
python WALKER_SEED_v1.py status
python WALKER_SEED_v1.py checkpoint --name baseline
python WALKER_SEED_v1.py contact "hello"
python WALKER_SEED_v1.py run --days 25
python WALKER_SEED_v1.py status
```

Choose a neutral runtime identifier returned by inspection/status and test it:

```bash
python WALKER_SEED_v1.py inspect r_0017
python WALKER_SEED_v1.py ablate r_0017 --days 10
```

Use replay and forks to compare futures from controlled states rather than inferring function from visualization alone.
