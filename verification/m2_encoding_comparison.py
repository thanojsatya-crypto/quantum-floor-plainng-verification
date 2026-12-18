"""
Milestone M2: Encoding Comparison
Compares One-Hot Encoding (M * N_valid qubits) against Binary Coordinate Encoding
(M * (ceil(log2(gx)) + ceil(log2(gy))) qubits) across all instances.
"""

import math
import json
import os


def binary_coord_qubits(m: int, gx: int, gy: int) -> int:
    bx = max(1, math.ceil(math.log2(gx))) if gx > 1 else 0
    by = max(1, math.ceil(math.log2(gy))) if gy > 1 else 0
    return m * (bx + by)


def main():
    instances = [
        ("Inst1_2x1", 2, 2, 1, 4),
        ("Inst2_3x1", 2, 3, 1, 6),
        ("Inst3_2x2", 2, 2, 2, 8),
        ("Inst4_3x2", 2, 3, 2, 12),
        ("Inst5_4x2", 2, 4, 2, 16),
        ("Floorplan_6x6 (2x2 macros)", 2, 5, 5, 50),
        ("Bench_7x7 (2x2 macros)", 3, 6, 6, 108),
    ]

    rows = []
    print("=== M2: ONE-HOT VS. BINARY COORDINATE ENCODING ===")
    print(f"{'Instance':<28} | {'Macros':<6} | {'Valid Grid':<10} | {'One-Hot Qubits':<14} | {'Binary Qubits':<13} | {'Reduction'}")
    print("-" * 92)

    for name, m, gx, gy, one_hot_q in instances:
        bin_q = binary_coord_qubits(m, gx, gy)
        red = (1.0 - bin_q / one_hot_q) * 100.0
        print(f"{name:<28} | {m:<6} | {f'{gx}x{gy}':<10} | {one_hot_q:<14} | {bin_q:<13} | {red:5.1f}%")
        rows.append({
            "instance": name,
            "macros": m,
            "valid_grid": f"{gx}x{gy}",
            "one_hot_qubits": one_hot_q,
            "binary_qubits": bin_q,
            "reduction_pct": round(red, 1),
        })

    out_path = os.path.join(os.path.dirname(__file__), "m2_encoding_table.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    print(f"\nSaved M2 encoding table to {out_path}")


if __name__ == "__main__":
    main()
