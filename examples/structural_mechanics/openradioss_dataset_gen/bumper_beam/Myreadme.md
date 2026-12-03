# Bumper Beam Dataset Generation — OpenCourant + PhysicsNeMo-Curator

Repository: `Myphysicsnemo`
Branch: `Crash2026`

Pipeline: DoE → FE input files → OpenCourant simulation → D3PLOT → PhysicsNeMo-Curator → VTP.

## 1. Update source code

Run from the repository root:

```bash
git checkout Crash2026
git pull origin Crash2026

cd examples/structural_mechanics/openradioss_dataset_gen/bumper_beam

export BUMPER_DIR="$(pwd)"
```

## 2. Generate FE models

Modify DoE parameters in `doe.json` if necessary.

```bash
python generate_dataset.py
```

Check the number of generated models:

```bash
find dataset -maxdepth 1 -type d -name 'run*' | wc -l
```

Expected: 135.

## 3. Generate global features

```bash
python restructure_global_features.py
```

Output: `global_features.json`.

## 4. Install dependencies

```bash
pip install vortex-radioss
```

## 5. Set OpenCourant environment

### Todai — WSL UbuntuD

```bash
export OPENRADIOSS_ROOT=/home/votrongnam/PROJECT/opencourant/OpenCourant
```

### YNU — WSL Ubuntu-AI

```bash
export OPENRADIOSS_ROOT=/home/votrongnam/AI_course/opencourant/OpenCourant
```

### Check executables

```bash
ls "$OPENRADIOSS_ROOT/exec/"*linux64_gf
```

Required executables:

```text
starter_linux64_gf
engine_linux64_gf
anim_to_vtk_linux64_gf
```

## 6. Run a single simulation (Debug mode)

```bash
cd "$BUMPER_DIR"

export MAX_PARALLEL_JOBS=1
export OMP_NUM_THREADS=8
export DEBUG_MODE=1

python run_simulations.py
```

Check simulation logs:

```bash
tail -n 30 dataset/run1/starter.log
tail -n 30 dataset/run1/engine.log
cat dataset/run1/d3plot_conv.log
```
Để theo dõi trực tiếp log của run1, mở một terminal WSL khác và chạy:
tail -f ~/AI_course/physicsnemo/Crash2026/examples/structural_mechanics/openradioss_dataset_gen/bumper_beam/dataset/run1/engine.log

Check the number of animation frames:

```bash
find dataset/run1 -name 'Bumper_Beam_AP_meshedA[0-9][0-9][0-9]' | wc -l
```

Expected: 51 frames.

## 7. Run all simulations

Recommended configuration: 4 parallel jobs × 4 threads = 16 threads.

```bash
cd "$BUMPER_DIR"

export MAX_PARALLEL_JOBS=4
export OMP_NUM_THREADS=4
export DEBUG_MODE=0

python run_simulations.py
```

Để theo dõi trực tiếp log của run1, mở một terminal WSL khác và chạy:
tail -f ~/AI_course/physicsnemo/Crash2026/examples/structural_mechanics/openradioss_dataset_gen/bumper_beam/dataset/run1/engine.log

Alternative configuration: 8 parallel jobs × 4 threads = 32 threads.

```bash
export MAX_PARALLEL_JOBS=8
export OMP_NUM_THREADS=4
export DEBUG_MODE=0

python run_simulations.py
```

Select only one configuration. Benchmark before using 32 threads. The batch runner also runs `run1` again.


## Stop / Kill OpenCourant simulations

Applicable to both Todai and YNU.

### 1. Stop the current simulation

```text
Ctrl + C
```

### 2. Kill Python batch runner and OpenCourant processes

```bash
pkill -f '[p]ython.*run_simulations.py'
pkill -f '/exec/starter_linux64_gf'
pkill -f '/exec/engine_linux64_gf'
pkill -f '/exec/anim_to_vtk_linux64_gf'
```

### 3. Force kill (if processes are still running)

```bash
pkill -9 -f '[p]ython.*run_simulations.py'
pkill -9 -f '/exec/starter_linux64_gf'
pkill -9 -f '/exec/engine_linux64_gf'
pkill -9 -f '/exec/anim_to_vtk_linux64_gf'
```

### 4. Check remaining processes

```bash
pgrep -af 'run_simulations.py|starter_linux64|engine_linux64|anim_to_vtk'
```

Expected: No output.

### Notes

- Run these commands in another WSL terminal.
- Stop the Python batch runner before killing solver processes.
- These commands stop all matching processes in the current WSL environment.
- Interrupted simulations may contain incomplete output files.



## 8. Rename D3PLOT files

```bash
cd "$BUMPER_DIR"

python ../common/rename_d3plot.py \
    --dataset-dir ./dataset \
    --base-name Bumper_Beam_AP_meshed
```

Check D3PLOT files:

```bash
find dataset -type f -name 'd3plot' | wc -l
```

Expected: 135.

## 9. Convert D3PLOT to VTP

### Set input and output directories

```bash
export RAW_DATA_DIR="$BUMPER_DIR/dataset"
export VTP_OUTPUT_DIR="$BUMPER_DIR/Bumper_Dataset"

mkdir -p "$VTP_OUTPUT_DIR"
```

### Move to PhysicsNeMo-Curator

```bash
cd ~/path/to/physicsnemo-curator
example: cd ~/PROJECT/physicsnemo-curator
```

Replace with the actual PhysicsNeMo-Curator directory.

### Run PhysicsNeMo-Curator

```bash
export PYTHONPATH="$PWD:$PWD/examples:$PYTHONPATH"

physicsnemo-curator-etl \
    --config-dir=examples/structural_mechanics/crash/config \
    --config-name=crash_etl \
    serialization_format=vtp \
    etl.source.input_dir="$RAW_DATA_DIR" \
    serialization_format.sink.output_dir="$VTP_OUTPUT_DIR" \
    etl.transformations.crash_transform.wall_threshold=-1.0 \
    etl.processing.num_processes=4
```

### Copy global features

```bash
cp "$BUMPER_DIR/global_features.json" "$VTP_OUTPUT_DIR/"
```

## 10. Check generated VTP dataset

```bash
cd "$VTP_OUTPUT_DIR"

ls -lh *.vtp

find . -maxdepth 1 -type f -name '*.vtp' | wc -l

du -sh .
```

Expected: 135 VTP files.

## 11. Final directory structure

```text
bumper_beam/
├── templates/
│   ├── Bumper_Beam_AP_meshed_0000.rad
│   └── Bumper_Beam_AP_meshed_0001.rad
├── doe.json
├── generate_dataset.py
├── run_simulations.py
├── restructure_global_features.py
├── global_features.json
│
├── dataset/
│   ├── run1/
│   │   ├── *.rad
│   │   ├── *.vtk
│   │   ├── d3plot
│   │   ├── d3plot01
│   │   └── ...
│   ├── ...
│   ├── run135/
│   ├── summary.json
│   └── summary.csv
│
└── Bumper_Dataset/
    ├── run1.vtp
    ├── run2.vtp
    ├── ...
    ├── run135.vtp
    ├── global_features.json
    ├── train/
    ├── validation/
    └── test/
```

## Notes

- Simulation duration: 100 ms.
- Animation output interval: 2 ms.
- Expected number of frames per simulation: 51.
- Default DoE: 135 simulations.
- The structure moves toward the stationary rigid pole.
- Python environment and PhysicsNeMo-Curator must be installed and activated.
- PhysicsNeMo-Curator installation paths on Todai and YNU have not yet been confirmed.
- Commands have been checked against the source code, but the complete pipeline has not yet been execution-tested.
- Train/validation/test splitting is performed separately before training.