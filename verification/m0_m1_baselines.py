"""
Milestones M0 & M1:
- M0: 5 floorplanning instances (4 to 16 qubits) with exact brute-force ground truth.
- M1: Classical baselines (Simulated Annealing + Exact ILP via scipy.optimize.milp)
      on the exact same instances and objective.
"""

import os
import sys
import time
import json
import random
import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "code")))
from quantum_floorplanner import QuantumFloorplanner


def check_bitstring(bits_int: int, n_qubits: int, fp: QuantumFloorplanner):
    b = [(bits_int >> i) & 1 for i in range(n_qubits)]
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


def solve_ilp_exact(fp: QuantumFloorplanner):
    """Exact ILP formulation of the same floorplanning problem using scipy.optimize.milp."""
    n = len(fp.rev_variables)
    # Pairwise variables z_{i,j} for each net's macro pair
    pairs = []
    pair_costs = []
    macro_name_to_idx = {m.name: idx for idx, m in enumerate(fp.macros)}
    for net in fp.nets:
        m1 = macro_name_to_idx[net.macro1]
        m2 = macro_name_to_idx[net.macro2]
        v1s = [idx for (m, x, y), idx in fp.variables.items() if m == m1]
        v2s = [idx for (m, x, y), idx in fp.variables.items() if m == m2]
        for vi in v1s:
            _, x1, y1 = fp.rev_variables[vi]
            for vj in v2s:
                _, x2, y2 = fp.rev_variables[vj]
                hpwl = (abs(x1 - x2) + abs(y1 - y2)) * fp.pitch * net.weight
                pairs.append((vi, vj))
                pair_costs.append(hpwl)

    num_vars = n + len(pairs)
    c = np.zeros(num_vars)
    c[n:] = pair_costs

    rows = []
    lb = []
    ub = []

    # 1. One-hot allocation per macro
    for m_idx in range(len(fp.macros)):
        row = np.zeros(num_vars)
        for (m, x, y), idx in fp.variables.items():
            if m == m_idx:
                row[idx] = 1.0
        rows.append(row)
        lb.append(1.0)
        ub.append(1.0)

    # 2. Non-overlap constraints
    for vi in range(n):
        m1, x1, y1 = fp.rev_variables[vi]
        w1, h1 = fp.macros[m1].width + fp.halo, fp.macros[m1].height + fp.halo
        for vj in range(vi + 1, n):
            m2, x2, y2 = fp.rev_variables[vj]
            if m1 == m2:
                continue
            w2, h2 = fp.macros[m2].width + fp.halo, fp.macros[m2].height + fp.halo
            if not (x1 + w1 <= x2 or x2 + w2 <= x1) and not (y1 + h1 <= y2 or y2 + h2 <= y1):
                row = np.zeros(num_vars)
                row[vi] = 1.0
                row[vj] = 1.0
                rows.append(row)
                lb.append(0.0)
                ub.append(1.0)

    # 3. McCormick linearization: z_{i,j} >= q_i + q_j - 1
    for p_idx, (vi, vj) in enumerate(pairs):
        row = np.zeros(num_vars)
        row[n + p_idx] = 1.0
        row[vi] = -1.0
        row[vj] = -1.0
        rows.append(row)
        lb.append(-1.0)
        ub.append(np.inf)

    constraints = LinearConstraint(np.array(rows), lb, ub)
    integrality = np.ones(num_vars)
    bounds = Bounds(0, 1)
    res = milp(c=c, integrality=integrality, bounds=bounds, constraints=constraints)
    return res.success, float(res.fun) if res.success else None


def main():
    random.seed(42)
    np.random.seed(42)

    instances = [
        ("Inst1_2x1", 2, 1, 1.0),
        ("Inst2_3x1", 3, 1, 1.0),
        ("Inst3_2x2", 2, 2, 1.5),
        ("Inst4_3x2", 3, 2, 1.5),
        ("Inst5_4x2", 4, 2, 2.0),
    ]

    ground_truth = []
    print("=== M0 & M1: EXACT GROUND TRUTH, SA, AND EXACT ILP (4 TO 16 QUBITS) ===")
    print(f"{'Instance':<12} | {'Qubits':<6} | {'Exact Opt':<10} | {'SA HPWL':<10} | {'SA (ms)':<9} | {'ILP HPWL':<10} | {'ILP (ms)':<9}")
    print("-" * 82)

    for name, gx, gy, weight in instances:
        fp = QuantumFloorplanner(core_width=gx, core_height=gy, grid_pitch=10.0, halo=0.0)
        fp.add_macro("u_ram_0", 10.0, 10.0)
        fp.add_macro("u_alu_0", 10.0, 10.0)
        fp.add_net("net_bus", "u_ram_0", "u_alu_0", weight=weight)
        Q, const = fp.build_qubo_dict(lambda_alloc=100.0, lambda_overlap=250.0)
        n_qubits = len(fp.rev_variables)

        # M0: Brute-force exact optimum
        best_hpwl = float("inf")
        legal_count = 0
        for bits_int in range(1 << n_qubits):
            legal, hpwl = check_bitstring(bits_int, n_qubits, fp)
            if legal:
                legal_count += 1
                best_hpwl = min(best_hpwl, hpwl)

        # M1a: Simulated Annealing
        t0 = time.perf_counter()
        sa_sol = fp.solve_simulated_annealing(Q, const, steps=2000, t_init=100.0)
        sa_ms = (time.perf_counter() - t0) * 1000.0
        sa_int = sum((bit << i) for i, bit in enumerate(sa_sol))
        sa_legal, sa_hpwl = check_bitstring(sa_int, n_qubits, fp)

        # M1b: Exact ILP
        t0 = time.perf_counter()
        ilp_ok, ilp_hpwl = solve_ilp_exact(fp)
        ilp_ms = (time.perf_counter() - t0) * 1000.0

        print(f"{name:<12} | {n_qubits:<6} | {best_hpwl:<10.1f} | {str(sa_hpwl):<10} | {sa_ms:<9.2f} | {ilp_hpwl:<10.1f} | {ilp_ms:<9.2f}")
        ground_truth.append({
            "instance": name,
            "grid": f"{gx}x{gy}",
            "qubits": n_qubits,
            "legal_states": legal_count,
            "exact_opt_hpwl": best_hpwl,
            "sa_hpwl": sa_hpwl,
            "sa_legal": sa_legal,
            "sa_ms": round(sa_ms, 2),
            "ilp_hpwl": ilp_hpwl,
            "ilp_ms": round(ilp_ms, 2),
        })

    out_json = os.path.join(os.path.dirname(__file__), "m0_m1_ground_truth.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(ground_truth, f, indent=2)
    print(f"\nSaved ground truth and M1 baselines to {out_json}")


if __name__ == "__main__":
    main()
