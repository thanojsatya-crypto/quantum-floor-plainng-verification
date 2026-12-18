"""
Pre-registered 8-Qubit Head-to-Head Experiment:
QAOA (AerSimulator + COBYLA) vs. Classical Simulated Annealing vs. Random Baseline
on the exact same 2-macro, 2x2 grid (8-qubit) QUBO instance.
"""

import time
import random
import numpy as np
from scipy.optimize import minimize
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "code")))
from quantum_floorplanner import QuantumFloorplanner


def is_legal_bitstring(bits: str, fp: QuantumFloorplanner):
    """Check one-hot allocation and non-overlap constraints; return (legal, hpwl)."""
    # Qiskit bitstring is little-endian (rightmost bit is qubit 0)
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
    if not res["drc_clean"]:
        return False, None
    return True, res["total_hpwl_um"]


def qubo_energy_from_bits(bits: str, Q: dict, const: float) -> float:
    b = [int(x) for x in reversed(bits)]
    e = const
    for (i, j), val in Q.items():
        if b[i] == 1 and b[j] == 1:
            e += val
    return e


def build_qaoa_circuit(n_qubits: int, h: list, J: dict, gamma: float, beta: float) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    qc.h(range(n_qubits))
    for i, hi in enumerate(h):
        if abs(hi) > 1e-6:
            qc.rz(2.0 * gamma * hi, i)
    for (i, j), Jij in J.items():
        if abs(Jij) > 1e-6:
            qc.rzz(2.0 * gamma * Jij, i, j)
    for i in range(n_qubits):
        qc.rx(2.0 * beta, i)
    qc.measure_all()
    return qc


def run_single_seed(seed: int, fp: QuantumFloorplanner, Q: dict, const: float, h: list, J: dict, n_qubits: int, shots: int = 1024):
    random.seed(seed)
    np.random.seed(seed)

    # 1. Random-Placement Baseline
    t0 = time.perf_counter()
    rand_legal = 0
    rand_best_hpwl = float("inf")
    for _ in range(shots):
        bits = "".join(random.choice("01") for _ in range(n_qubits))
        legal, hpwl = is_legal_bitstring(bits, fp)
        if legal:
            rand_legal += 1
            rand_best_hpwl = min(rand_best_hpwl, hpwl)
    rand_time = (time.perf_counter() - t0) * 1000.0

    # 2. Classical Simulated Annealing
    t0 = time.perf_counter()
    sa_sol = fp.solve_simulated_annealing(Q, const, steps=2000, t_init=100.0)
    sa_bits = "".join(str(x) for x in reversed(sa_sol))
    sa_legal, sa_hpwl = is_legal_bitstring(sa_bits, fp)
    sa_time = (time.perf_counter() - t0) * 1000.0

    # 3. QAOA (p=1, AerSimulator, COBYLA optimizer)
    sim = AerSimulator()
    t0 = time.perf_counter()

    def objective(params):
        gamma, beta = params
        qc = build_qaoa_circuit(n_qubits, h, J, gamma, beta)
        counts = sim.run(transpile(qc, sim), shots=256, seed_simulator=seed).result().get_counts()
        exp_e = sum(qubo_energy_from_bits(b, Q, const) * c for b, c in counts.items()) / 256.0
        return exp_e

    res_opt = minimize(objective, x0=[0.5, 0.5], method="COBYLA", options={"maxiter": 25})
    opt_gamma, opt_beta = res_opt.x
    final_qc = build_qaoa_circuit(n_qubits, h, J, opt_gamma, opt_beta)
    final_counts = sim.run(transpile(final_qc, sim), shots=shots, seed_simulator=seed).result().get_counts()
    qaoa_time = (time.perf_counter() - t0) * 1000.0

    qaoa_legal = 0
    qaoa_best_hpwl = float("inf")
    qaoa_best_count = 0
    for bits, c in final_counts.items():
        legal, hpwl = is_legal_bitstring(bits, fp)
        if legal:
            qaoa_legal += c
            if hpwl < qaoa_best_hpwl:
                qaoa_best_hpwl = hpwl
                qaoa_best_count = c
            elif hpwl == qaoa_best_hpwl:
                qaoa_best_count += c

    return {
        "rand_feas": rand_legal / shots * 100.0,
        "rand_legal": rand_legal,
        "rand_hpwl": rand_best_hpwl,
        "rand_time": rand_time,
        "sa_legal": sa_legal,
        "sa_hpwl": sa_hpwl,
        "sa_time": sa_time,
        "qaoa_feas": qaoa_legal / shots * 100.0,
        "qaoa_legal": qaoa_legal,
        "qaoa_hpwl": qaoa_best_hpwl,
        "qaoa_best_count": qaoa_best_count,
        "qaoa_time": qaoa_time,
    }


def main():
    # Exact shared instance: 2 macros (10x10 um each) on 2x2 grid (pitch=10 um) -> 2 * 4 = 8 qubits
    fp = QuantumFloorplanner(core_width=2, core_height=2, grid_pitch=10.0, halo=0.0)
    fp.add_macro("u_ram_0", width_um=10.0, height_um=10.0)
    fp.add_macro("u_alu_0", width_um=10.0, height_um=10.0)
    fp.add_net("net_data_bus", "u_ram_0", "u_alu_0", weight=1.5)

    Q, const = fp.build_qubo_dict(lambda_alloc=100.0, lambda_overlap=250.0)
    n_qubits = len(fp.rev_variables)
    assert n_qubits == 8, f"Expected 8 qubits, got {n_qubits}"

    # Convert QUBO to Ising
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

    shots = 1024
    seeds = list(range(10))
    results = [run_single_seed(s, fp, Q, const, h, J, n_qubits, shots) for s in seeds]

    rand_feas = [r["rand_feas"] for r in results]
    qaoa_feas = [r["qaoa_feas"] for r in results]
    qaoa_best_counts = [r["qaoa_best_count"] for r in results]

    print("=== 8-QUBIT HEAD-TO-HEAD EXPERIMENT (10 SEEDS: 0..9, 1024 SHOTS EACH) ===")
    print(f"{'Seed':<5} | {'Random Legal':<18} | {'QAOA Legal':<18} | {'QAOA 15.0um':<12} | {'SA Result'}")
    print("-" * 82)
    for s, r in zip(seeds, results):
        sa_str = f"legal ({r['sa_hpwl']}um)" if r["sa_legal"] else "illegal"
        print(f"{s:<5} | {r['rand_legal']:>3}/1024 ({r['rand_feas']:5.2f}%) | {r['qaoa_legal']:>3}/1024 ({r['qaoa_feas']:5.2f}%) | {r['qaoa_best_count']:>3}/1024     | {sa_str}")
    print("-" * 82)
    print(f"Random Feasibility: mean {np.mean(rand_feas):.2f}% (range {min(rand_feas):.2f}% - {max(rand_feas):.2f}%)")
    print(f"QAOA Feasibility:   mean {np.mean(qaoa_feas):.2f}% (range {min(qaoa_feas):.2f}% - {max(qaoa_feas):.2f}%)")
    print(f"QAOA 15.0um Shots:  mean {np.mean(qaoa_best_counts):.1f} (range {min(qaoa_best_counts)} - {max(qaoa_best_counts)})")
    print(f"SA Legal 15.0um:    {sum(1 for r in results if r['sa_legal'] and r['sa_hpwl']==15.0)}/10 seeds (single returned solution per call)")


if __name__ == "__main__":
    main()
