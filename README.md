# Quantum Floorplanning for VLSI Physical Design: QUBO/QAOA Formulation and Benchmark
**Subtitle:** A QUBO/QAOA formulation benchmarked against exact and classical solvers on small instances, with a scaling analysis of qubit and classical costs.  
**Process Technology:** SkyWater 130nm (`sky130A`) | **EDA Flow:** OpenLane 2 Classic + Qiskit (`AerSimulator`) + SciPy (`milp`, `COBYLA`)

---

## 📌 Overview & Scope

**Q-Floorplan** formulates 2D VLSI macro floorplanning as a **Quadratic Unconstrained Binary Optimization (QUBO)** problem, maps it to an **Ising Hamiltonian**, and solves a small-scale proof-of-concept using **variational quantum optimization (QAOA)** on Qiskit `AerSimulator`.

> **Important Scope Clarifications:**
> * **What is quantum:** The **floorplanning optimizer** (QUBO + Ising + QAOA) is the quantum component. The RTL circuits being laid out (`quantum_sifter_core.v` and `quantum_alu_8bit_core.v`) are **ordinary classical combinational Verilog logic**.
> * **No quantum speedup claimed:** QAOA on a simulator or NISQ device does not provide a quantum speedup for floorplanning, and superposition alone does not search faster.
> * **Placement source vs. GDS:** The `.cfg` files (`verification/macro_placement.cfg`, `verification/macro_placement_alu8.cfg`) come from the Python solver's output, whereas the OpenLane 2 SkyWater 130nm GDSII runs in `artifacts/` used **OpenLane's default standard-cell placement** (physical design signoff in OpenLane, no fabrication).

---

## 📁 Repository Structure

```
quantum-floorplanning-verification/
├── code/                      # Core Quantum Optimization & Floorplanning Engines
│   ├── quantum_floorplanner.py       # Unified QUBO/Ising builder, Qiskit QAOA (AerSimulator), & DRC checker
│   ├── qaoa_floorplan_circuit.py     # Ising Hamiltonian mapper (Z and ZZ couplings)
│   └── qaoa_circuit_sample.py        # Parameterized Qiskit QAOA Ansatz circuit
│
├── verification/              # Physical Verification & Comparative Benchmarks
│   ├── qaoa_vs_sa_8qubit.py              # 10-seed 8-qubit QAOA (1 restart) vs. SA vs. Random
│   ├── qaoa_vs_sa_8qubit_results.txt     # Raw 10-seed output table (seeds 0..9)
│   ├── m0_m1_baselines.py                # 5-instance ground truth (4-16 qubits), SA, & Exact ILP
│   ├── m2_encoding_comparison.py         # One-Hot vs. Binary Coordinate encoding
│   ├── m3_qaoa_depth_sweep.py            # QAOA p=1,2,3 sweep (10 seeds, 3 restarts/seed)
│   ├── m4_m5_budget_and_scaling.py       # Fixed-budget comparison & 2-to-30 macro scaling
│   ├── m6_noise_model.py                 # Depolarizing noise model in AerSimulator
│   ├── m0_m6_clean_run_output.txt        # Raw stdout from clean run of M0-M6 scripts
│   ├── quantum_vs_classical_benchmark.py # 108-qubit 3-macro SA benchmark
│   ├── macro_placement.cfg               # Exported macro placement directives (2 macros)
│   └── macro_placement_alu8.cfg          # ALU placement, 3 blocks
│
├── source_for_testing/        # Synthesizable Classical RTL Verilog Hardware Sources
│   ├── quantum_sifter_core.v        # 3-Block combinational sifter/oracle logic RTL
│   └── quantum_alu_8bit_core.v      # 3-Block combinational 8-bit ALU RTL
│
└── artifacts/                 # Physical Design Signoff Deliverables (OpenLane, no fabrication)
    ├── logicfoundry_physical_shell.gds # Signoff GDSII layout stream (OpenLane default placement)
    ├── logicfoundry_physical_shell.def # Placement & routing DEF file
    ├── metrics.json                    # Full OpenLane physical metrics report
    └── metrics.csv                     # Extracted timing, area, power summary
```

---

## 1. Problem Formulation: The Floorplanning QUBO

We discretize the chip core into a 2D grid with pitch $P = 10\,\mu\text{m}$. Binary variable $q_{m, x, y} \in \{0, 1\}$ equals $1$ if macro $m$ is placed at grid site $(x, y)$.

### Objective Function
$$\min \mathcal{H} = H_{\text{wire}} + \lambda_{\text{alloc}} H_{\text{alloc}} + \lambda_{\text{overlap}} H_{\text{overlap}}$$

1. **Allocation Constraint ($H_{\text{alloc}}$):** Ensures each macro is placed at exactly one site:
   $$H_{\text{alloc}} = \sum_{m} \left( \sum_{x, y} q_{m, x, y} - 1 \right)^2$$
2. **Non-Overlap & Spacing Penalty ($H_{\text{overlap}}$):** Penalizes macro bounding-box collisions (including a $10\,\mu\text{m}$ geometric margin in the QUBO model):
   $$H_{\text{overlap}} = \sum_{m_1 < m_2} \sum_{\text{colliding sites}} q_{m_1, x_1, y_1} \cdot q_{m_2, x_2, y_2}$$
3. **Half-Perimeter Wirelength ($H_{\text{wire}}$):** Minimizes Manhattan wirelength between connected macros:
   $$H_{\text{wire}} = \sum_{\text{nets } n} W_n \sum_{x_1, y_1} \sum_{x_2, y_2} (|x_1 - x_2| + |y_1 - y_2|) P \cdot q_{m_1, x_1, y_1} q_{m_2, x_2, y_2}$$

> **Penalty Weight Hierarchy:**  
> $\lambda_{\text{alloc}} \gg \lambda_{\text{overlap}} > \max(H_{\text{wire}})$ so that hard constraints dominate the objective.

---

## 2. QAOA Method & Scalability Limits

Binary variables are mapped to Pauli-$Z$ spin operators ($q_i = \frac{I - Z_i}{2}$), yielding:
$$H_{\text{Ising}} = \text{offset} + \sum_{i} h_i Z_i + \sum_{i < j} J_{ij} Z_i Z_j$$

* **QAOA Settings & Scope:** Depth $p = 1$ (fixed parameters, no classical optimizer loop), Hadamard superposition, $R_z / R_{zz}$ cost unitary, $R_x$ mixer unitary, executed on Qiskit `AerSimulator` with **1,024 shots**.
  * The 4-qubit `AerSimulator` run demonstrates **end-to-end pipeline execution** (not optimization quality—the distribution is nearly flat, e.g., `|1100>` at 116 counts vs. `|1010>` at 114 counts).
* **Scalability Limit:** The variable count scales as $O(M \cdot N^2)$ (macros $\times$ grid sites), and $H_{\text{wire}}$ is quadratic in both.
  * **Largest QUBO instance built (not executed on QAOA):** **108 qubits** (3 macros of size $2 \times 2$ on a $7 \times 7$ core, giving $(7 - 2 + 1)^2 = 36$ valid sites per macro, $3 \times 36 = 108$).
  * **2-Macro SA instance (`code/quantum_floorplanner.py`):** **50 qubits** (2 macros of size $2 \times 2$ on a $6 \times 6$ core, giving $(6 - 2 + 1)^2 = 25$ valid sites per macro, $2 \times 25 = 50$).
  * **Largest Qiskit `AerSimulator` circuit executed:** **8 qubits** (`Inst3_2x2` in `qaoa_vs_sa_8qubit.py`, `m3_qaoa_depth_sweep.py`, and `m6_noise_model.py`). Classical simulators cannot execute 50–108 qubit QAOA circuits directly, and NISQ hardware introduces gate noise.

---

## 3. 8-Qubit Head-to-Head Experiment (QAOA vs. SA vs. Random)

* **8-Qubit Same-Instance Experiment (`verification/qaoa_vs_sa_8qubit.py`):**
  10-seed sweep (`seeds 0..9`, 1,024 shots each) on a 2-macro ($10 \times 10\,\mu\text{m}$), $2 \times 2$ grid ($10\,\mu\text{m}$ pitch, 8 qubits):
  * **Random Baseline:** mean feasibility **$4.79\%$** (range $3.81\%\text{--}6.45\%$), best legal HPWL **$15.0\,\mu\text{m}$**.
  * **Simulated Annealing:** `n/a (single returned solution, legal)` — returned a legal **$15.0\,\mu\text{m}$** placement in **$10/10$** seeds.
  * **QAOA ($p=1$, COBYLA, transverse-field mixer):** mean feasibility **$4.21\%$** (range $0.39\%\text{--}8.50\%$), legal **$15.0\,\mu\text{m}$** placements in mean **$24.8$** shots (range $1\text{--}60$ of $1,024$).
  * **Scoped Conclusion:** Across 10 seeds, QAOA feasibility ($4.21\%$ mean, range $0.39\%\text{--}8.50\%$) is comparable to random sampling ($4.79\%$ mean, range $3.81\%\text{--}6.45\%$) and shows high seed-to-seed variance, while SA returned a legal $15.0\,\mu\text{m}$ placement in all 10 seeds (one returned solution per call, not a sampling feasibility rate). Feasibility and solution quality are distinct—for example, seed 0 produced 87 legal shots but only 1 at $15.0\,\mu\text{m}$, whereas seed 4 produced only 4 legal shots. On this tiny 8-qubit instance with $p=1$ and a standard transverse-field mixer, the experiment does not separate QAOA from random sampling on feasibility. Constraint-preserving mixers (such as XY-mixers) are left as future work.

  | Seed | Random Legal | QAOA Legal | QAOA Legal $15.0\,\mu\text{m}$ Shots | SA Result (1 call) |
  | :--- | :--- | :--- | :--- | :--- |
  | 0 | $40/1024$ ($3.91\%$) | $87/1024$ ($8.50\%$) | $1/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 1 | $51/1024$ ($4.98\%$) | $45/1024$ ($4.39\%$) | $27/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 2 | $55/1024$ ($5.37\%$) | $67/1024$ ($6.54\%$) | $60/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 3 | $39/1024$ ($3.81\%$) | $24/1024$ ($2.34\%$) | $20/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 4 | $53/1024$ ($5.18\%$) | $4/1024$ ($0.39\%$) | $1/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 5 | $50/1024$ ($4.88\%$) | $31/1024$ ($3.03\%$) | $29/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 6 | $42/1024$ ($4.10\%$) | $51/1024$ ($4.98\%$) | $26/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 7 | $66/1024$ ($6.45\%$) | $60/1024$ ($5.86\%$) | $39/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 8 | $44/1024$ ($4.30\%$) | $29/1024$ ($2.83\%$) | $16/1024$ | legal ($15.0\,\mu\text{m}$) |
  | 9 | $50/1024$ ($4.88\%$) | $33/1024$ ($3.22\%$) | $29/1024$ | legal ($15.0\,\mu\text{m}$) |
---

## 4. OpenLane 2 SkyWater 130nm Flow Results (Default Placement)

* **OpenLane 2 SkyWater 130nm Flow (`artifacts/`):** Using OpenLane's default standard-cell placement (independent of the 8-qubit QAOA sweep above), `quantum_sifter_core.v` achieved **0 Magic/KLayout DRC errors**, **0 Netgen LVS mismatches**, **49 standard cells**, **$207.70\,\mu\text{m}^2$** cell area, **$340\,\mu\text{m}$** routed wirelength, and **$+4.775\,\text{ns}$** nominal setup slack. `quantum_alu_8bit_core.v` passed **64 sampled simulation vectors** (not exhaustive verification).

---

## 5. How to Run

```bash
# Install Qiskit and AerSimulator
pip install qiskit qiskit-aer

# Run unified QUBO builder, 4-qubit fixed-parameter QAOA (AerSimulator), and DRC verifier (50-qubit 2-macro instance)
python code/quantum_floorplanner.py

# Run 8-qubit 10-seed QAOA (1 restart, COBYLA) vs Simulated Annealing vs Random
python verification/qaoa_vs_sa_8qubit.py

# Run M0-M6 milestone suite
python verification/m0_m1_baselines.py
python verification/m2_encoding_comparison.py
python verification/m3_qaoa_depth_sweep.py
python verification/m4_m5_budget_and_scaling.py
python verification/m6_noise_model.py

# Run 108-qubit 3-macro classical simulated annealing benchmark
python verification/quantum_vs_classical_benchmark.py
```

---

## 6. What I Wrote vs. What I Used

* **What I wrote:**
  * The QUBO floorplanning formulation (`H_alloc`, `H_overlap`, `H_wire`) and Ising mapping (`q = (I - Z)/2`) in `code/quantum_floorplanner.py` and `code/qaoa_floorplan_circuit.py`.
  * The Python geometric DRC/boundary checker and OpenLane `macro_placement.cfg` exporter.
  * The 10-seed 8-qubit QAOA vs. Simulated Annealing vs. Random experiment (`verification/qaoa_vs_sa_8qubit.py`) and the classical RTL test designs (`source_for_testing/`).
* **What I used (open-source tools):**
  * **Qiskit & Qiskit Aer (`AerSimulator`)** for building and simulating the QAOA circuits.
  * **SciPy (`COBYLA`, `milp`)** for optimizing $(\gamma, \beta)$ in QAOA and solving the exact ILP baseline.
  * **OpenLane 2 Classic (Yosys, OpenROAD, Magic, KLayout, Netgen)** and **SkyWater 130nm PDK (`sky130A`)** for the default-placement RTL-to-GDSII flow.
---

## 7. Classical-vs-Quantum Comparison (M0–M6 Summary)

* **Representation:** Classical SA and Exact ILP (`scipy.optimize.milp`) operate directly on integer/binary coordinates. QAOA encodes the same problem as an Ising Hamiltonian ($h_i Z_i + J_{ij} Z_i Z_j$) and samples from a parameterized quantum state.
* **Search:** Classical SA accepts or rejects moves via thermal probability and solved all 5 small instances (4–16 qubits) to the exact optimum in **$4.81\text{--}15.95\,\text{ms}$** (while Exact ILP took **$9.84\text{--}24.09\,\text{ms}$**, `m0_m1_baselines.py`, table below). QAOA samples from a parameterized state; its legal-shot rate was low and varied across seeds. In Section 3 (`qaoa_vs_sa_8qubit.py`, **1 restart**), $p=1$ mean feasibility was $4.21\%$ (comparable to random's $4.79\%$). In `m3_qaoa_depth_sweep.py` (**best of 3 random restarts per seed**), mean feasibility rose from $10.89\%$ ($p=1$) to $14.82\%$ ($p=2$) to $16.63\%$ ($p=3$); because this uses best-of-3 selection, it is **not a like-for-like comparison** against the single-draw random baseline ($4.79\%$). Under depolarizing gate noise (`m6_noise_model.py`, single fixed-parameter $p=3$ circuit at `seed=42`), feasibility degraded from $14.16\%$ ($0\%$ noise) to $4.49\%$ ($2\%$ noise).
* **Cost & Scaling:** Classical SA scaled smoothly to 30 macros on a $10 \times 10$ grid in $17.49\,\text{s}$ (`m4_m5_budget_and_scaling.py`). One-hot QUBO at 30 macros requires $3,000$ qubits ($2^{3000} \times 16\,\text{B}$ statevector memory). Binary coordinate encoding (`m2_encoding_comparison.py`) reduces qubit count by **$33.3\%$** (`Inst2_3x1`, $3 \times 1$ grid: $6 \to 4$ qubits) up to **$83.3\%$** (`Bench_7x7`, $7 \times 7$ core with $2 \times 2$ macros: $108 \to 18$ qubits) at the cost of higher-order interactions.
* **Verdict:** On all tested instances, classical SA and Exact ILP are faster and more reliable than QAOA. **No quantum speedup is demonstrated.** The value of the study is a reproducible, end-to-end benchmark of QUBO/QAOA feasibility, depth sensitivity, noise degradation, and scaling limits against exact classical baselines.

*Exact Opt: brute-force enumeration over all $2^n$ bitstrings (practical up to ~16–20 qubits), cross-checked with Exact ILP (`scipy.optimize.milp`).*

| Instance | Grid | Qubits | Exact Opt (HPWL) | SA HPWL | ILP HPWL |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `Inst1_2x1` | $2 \times 1$ | 4 | $10.0\,\mu\text{m}$ | $10.0\,\mu\text{m}$ ($4.81\,\text{ms}$) | $10.0\,\mu\text{m}$ ($24.09\,\text{ms}$) |
| `Inst2_3x1` | $3 \times 1$ | 6 | $10.0\,\mu\text{m}$ | $10.0\,\mu\text{m}$ ($5.45\,\text{ms}$) | $10.0\,\mu\text{m}$ ($20.72\,\text{ms}$) |
| `Inst3_2x2` | $2 \times 2$ | 8 | $15.0\,\mu\text{m}$ | $15.0\,\mu\text{m}$ ($8.59\,\text{ms}$) | $15.0\,\mu\text{m}$ ($9.84\,\text{ms}$) |
| `Inst4_3x2` | $3 \times 2$ | 12 | $15.0\,\mu\text{m}$ | $15.0\,\mu\text{m}$ ($11.21\,\text{ms}$) | $15.0\,\mu\text{m}$ ($10.23\,\text{ms}$) |
| `Inst5_4x2` | $4 \times 2$ | 16 | $20.0\,\mu\text{m}$ | $20.0\,\mu\text{m}$ ($15.95\,\text{ms}$) | $20.0\,\mu\text{m}$ ($16.25\,\text{ms}$) |

### M4: Fixed-Budget Comparison (`Inst3_2x2`, 8 Qubits, 1,024 Evaluations/Shots)
All three methods tie at $15.0\,\mu\text{m}$ on this 8-qubit instance, so this fixed-budget check does not separate them.

| Method | Best Legal HPWL | Approx. Ratio |
| :--- | :--- | :--- |
| Random (`1,024` samples) | $15.0\,\mu\text{m}$ | $1.000$ |
| SA (`1,024` steps) | $15.0\,\mu\text{m}$ | $1.000$ |
| QAOA $p=3$ (`1,024` shots) | $15.0\,\mu\text{m}$ | $1.000$ |

### M6: Depolarizing Noise Impact on $p=3$ QAOA (8 Qubits, 1,024 Shots, `seed=42`)
*Note: This noise sweep is from a single seed (`seed=42`); while feasibility degrades monotonically, the legal $15.0\,\mu\text{m}$ shot counts do not follow a monotonic trend.*
| 1Q / 2Q Error Rate | Feasibility (%) | Legal $15.0\,\mu\text{m}$ Shots |
| :--- | :--- | :--- |
| `0.000` | $14.16\%$ | $16/1024$ |
| `0.001` | $12.60\%$ | $15/1024$ |
| `0.005` | $7.42\%$ | $21/1024$ |
| `0.010` | $6.35\%$ | $43/1024$ |
| `0.020` | $4.49\%$ | $21/1024$ |
