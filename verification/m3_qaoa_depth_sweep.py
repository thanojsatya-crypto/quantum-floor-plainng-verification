"""
Milestone M3: QAOA Depth Sweep (p = 1, 2, 3)
Runs 10 seeds (0..9) with 3 random restarts per seed on Inst3_2x2 (8 qubits).
Reports feasibility %, approximation ratio, and fraction of shots at exact optimum (15.0 um).
"""

import os
import sys
import time
import json
import random
import numpy as np
from scipy.optimize import minimize
from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Parameter
from qiskit_aer import AerSimulator

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "code")))
from quantum_floorplanner import QuantumFloorplanner


def is_legal_bitstring(bits: str, fp: QuantumFloorplanner):
    b = [int(x) for x in reversed(bits)]
    placement = {}
    for m_idx, macro in enumerate(fp.macros):
        m_vars = [idx for (m, x, y), idx in fp.variables.items() if m == m_idx]
        ones = [idx for idx in m_vars if b[idx] == 1]
        if len(ones) != 1:
            return False, None
        _, x, y = fp.rev_variables[ones[0]]
        placement[macro.name] = (x * fp.pitch, y * fp.pitch)
    res = fp.verify_floorplan(placement)
    return (True, res["total_hpwl_um"]) if res["drc_clean"] else (False, None)


def qubo_energy(bits: str, Q: dict, const: float) -> float:
    b = [int(x) for x in reversed(bits)]
    e = const
    for (i, j), val in Q.items():
        if b[i] == 1 and b[j] == 1:
            e += val
    return e


def build_param_qaoa_p(n_qubits: int, h: list, J: dict, p: int):
    gammas = [Parameter(f"g_{k}") for k in range(p)]
    betas = [Parameter(f"b_{k}") for k in range(p)]
    qc = QuantumCircuit(n_qubits)
    qc.h(range(n_qubits))
    for gamma, beta in zip(gammas, betas):
        for i, hi in enumerate(h):
            if abs(hi) > 1e-6:
                qc.rz(2.0 * gamma * hi, i)
        for (i, j), Jij in J.items():
            if abs(Jij) > 1e-6:
                qc.rzz(2.0 * gamma * Jij, i, j)
        for i in range(n_qubits):
            qc.rx(2.0 * beta, i)
    qc.measure_all()
    return qc, gammas + betas


def main():
    fp = QuantumFloorplanner(core_width=2, core_height=2, grid_pitch=10.0, halo=0.0)
    fp.add_macro("u_ram_0", 10.0, 10.0)
    fp.add_macro("u_alu_0", 10.0, 10.0)
    fp.add_net("net_data_bus", "u_ram_0", "u_alu_0", weight=1.5)
    Q, const = fp.build_qubo_dict(lambda_alloc=100.0, lambda_overlap=250.0)
    n_qubits = len(fp.rev_variables)
    exact_opt = 15.0

    h = [0.0] * n_qubits
    J = {}
    for (i, j), q_val in Q.items():
        if i == j:
            h[i] -= q_val / 2.0
        else:
            h[i] -= q_val / 4.0
            h[j] -= q_val / 4.0
            lo, hi = min(i, j), max(i, j)
            J[(lo, hi)] = J.get((lo, hi), 0.0) + q_val / 4.0

    sim = AerSimulator()
    shots = 1024
    seeds = list(range(10))
    restarts = 3
    summary = []

    print("=== M3: QAOA DEPTH SWEEP (p = 1, 2, 3 | 10 SEEDS | 3 RESTARTS/SEED) ===")
    for p in [1, 2, 3]:
        feas_list = []
        opt_frac_list = []
        approx_ratios = []
        t_start = time.perf_counter()

        param_qc, param_syms = build_param_qaoa_p(n_qubits, h, J, p)
        t_qc = transpile(param_qc, sim)

        for seed in seeds:
            rng = np.random.default_rng(seed)
            best_energy = float("inf")
            best_params = None

            def obj(params):
                bound = t_qc.assign_parameters(dict(zip(param_syms, params)))
                counts = sim.run(bound, shots=256, seed_simulator=seed).result().get_counts()
                return sum(qubo_energy(b, Q, const) * c for b, c in counts.items()) / 256.0

            for _ in range(restarts):
                x0 = rng.uniform(0.1, 2.0, size=2 * p)
                res = minimize(obj, x0=x0, method="COBYLA", options={"maxiter": 20})
                if res.fun < best_energy:
                    best_energy = res.fun
                    best_params = res.x

            final_qc = t_qc.assign_parameters(dict(zip(param_syms, best_params)))
            counts = sim.run(final_qc, shots=shots, seed_simulator=seed).result().get_counts()

            legal_shots = 0
            opt_shots = 0
            best_hpwl = float("inf")
            for bits, c in counts.items():
                legal, hpwl = is_legal_bitstring(bits, fp)
                if legal:
                    legal_shots += c
                    best_hpwl = min(best_hpwl, hpwl)
                    if hpwl == exact_opt:
                        opt_shots += c

            feas_list.append(legal_shots / shots * 100.0)
            opt_frac_list.append(opt_shots / shots * 100.0)
            if best_hpwl < float("inf"):
                approx_ratios.append(best_hpwl / exact_opt)

        elapsed_s = time.perf_counter() - t_start
        row = {
            "p": p,
            "feas_mean_pct": round(float(np.mean(feas_list)), 2),
            "feas_min_pct": round(float(min(feas_list)), 2),
            "feas_max_pct": round(float(max(feas_list)), 2),
            "opt_shots_mean_pct": round(float(np.mean(opt_frac_list)), 2),
            "approx_ratio_mean": round(float(np.mean(approx_ratios)), 3) if approx_ratios else None,
            "time_s": round(elapsed_s, 1),
        }
        summary.append(row)
        print(f"p={p} | Feas: {row['feas_mean_pct']:5.2f}% ({row['feas_min_pct']:.2f}%-{row['feas_max_pct']:.2f}%) | "
              f"Opt Shots: {row['opt_shots_mean_pct']:5.2f}% | Approx Ratio: {row['approx_ratio_mean']} | Time: {row['time_s']}s")

    out_path = os.path.join(os.path.dirname(__file__), "m3_qaoa_sweep_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved M3 sweep results to {out_path}")


if __name__ == "__main__":
    main()
