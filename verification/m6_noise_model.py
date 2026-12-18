"""
Milestone M6 (Optional): Depolarizing Noise Model in Qiskit Aer
Evaluates how feasibility of p=3 QAOA degrades under depolarizing gate noise
on Inst3_2x2 (8 qubits, 1,024 shots).
"""

import os
import sys
import json
import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, depolarizing_error

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "code")))
from quantum_floorplanner import QuantumFloorplanner


def is_legal(bits: str, fp: QuantumFloorplanner):
    b = [int(x) for x in reversed(bits)]
    p = {}
    for m_idx, m in enumerate(fp.macros):
        m_vars = [idx for (mi, x, y), idx in fp.variables.items() if mi == m_idx]
        ones = [idx for idx in m_vars if b[idx] == 1]
        if len(ones) != 1:
            return False, None
        _, x, y = fp.rev_variables[ones[0]]
        p[m.name] = (x * 10.0, y * 10.0)
    res = fp.verify_floorplan(p)
    return (True, res["total_hpwl_um"]) if res["drc_clean"] else (False, None)


def main():
    fp = QuantumFloorplanner(core_width=2, core_height=2, grid_pitch=10.0, halo=0.0)
    fp.add_macro("u_ram_0", 10.0, 10.0)
    fp.add_macro("u_alu_0", 10.0, 10.0)
    fp.add_net("net_data_bus", "u_ram_0", "u_alu_0", weight=1.5)
    Q, _ = fp.build_qubo_dict(lambda_alloc=100.0, lambda_overlap=250.0)
    n_qubits = len(fp.rev_variables)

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

    # Build p=3 QAOA circuit with fixed parameters
    qc = QuantumCircuit(n_qubits)
    qc.h(range(n_qubits))
    for g, b in [(0.8, 0.5), (1.1, 0.4), (1.4, 0.3)]:
        for i, hi in enumerate(h):
            if abs(hi) > 1e-6:
                qc.rz(2.0 * g * hi, i)
        for (i, j), Jij in J.items():
            if abs(Jij) > 1e-6:
                qc.rzz(2.0 * g * Jij, i, j)
        for i in range(n_qubits):
            qc.rx(2.0 * b, i)
    qc.measure_all()

    noise_levels = [0.0, 0.001, 0.005, 0.01, 0.02]
    results = []
    print("=== M6: DEPOLARIZING NOISE IMPACT ON p=3 QAOA (8 QUBITS, 1024 SHOTS) ===")
    print(f"{'1Q/2Q Error Rate':<18} | {'Feasibility (%)':<16} | {'Legal 15.0um Shots'}")
    print("-" * 58)

    for err in noise_levels:
        if err == 0.0:
            sim = AerSimulator()
        else:
            nm = NoiseModel()
            nm.add_all_qubit_quantum_error(depolarizing_error(err, 1), ["h", "rz", "rx"])
            nm.add_all_qubit_quantum_error(depolarizing_error(min(1.0, err * 2.0), 2), ["rzz", "cx"])
            sim = AerSimulator(noise_model=nm)

        counts = sim.run(transpile(qc, sim), shots=1024, seed_simulator=42).result().get_counts()
        legal_c = 0
        opt_c = 0
        for bits, c in counts.items():
            ok, hpwl = is_legal(bits, fp)
            if ok:
                legal_c += c
                if hpwl == 15.0:
                    opt_c += c
        feas = legal_c / 1024.0 * 100.0
        print(f"{err:<18.3f} | {feas:6.2f}%          | {opt_c}/1024")
        results.append({"error_rate": err, "feasibility_pct": round(feas, 2), "opt_shots": opt_c})

    out_path = os.path.join(os.path.dirname(__file__), "m6_noise_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)


if __name__ == "__main__":
    main()
