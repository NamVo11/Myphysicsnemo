LS-DYNA chassis 225-run dataset generator.

1. Place the verified, converged 11-state LS-DYNA deck in templates/chassis_frame.k (local; ignored).
2. python generate_dataset.py --dry-run
3. python generate_dataset.py --only Run001
4. python run_simulations.py --solver /path/to/native-lsdyna-smp --only Run001
5. After validating Run001: python generate_dataset.py ; python run_simulations.py --solver /path/to/native-lsdyna-smp

For Windows LS-DYNA .exe, use Windows Python (not Linux WSL Python); use a Linux binary on WSL.
Each run receives all 8 cores: NCPU=8, 1 job at a time.
Each run retains all d3plot* continuation files. Run001 is 4mm,-8000N,+8000N.
Only SECTION_SHELL SECID=2 and the two opposite Z point loads change. The load node IDs are detected in template; no node-ID hardcoding.
The generator writes global_features.json to the adjacent chassis_frame training experiment on full generation.
Caution: solver_status.success does NOT certify 11 states. Verify separately during Curator conversion.
