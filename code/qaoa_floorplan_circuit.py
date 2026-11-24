"""
Quantum Approximate Optimization Algorithm (QAOA) Circuit Generator
for Macro Floorplanning & Physical Verification

Converts the 2-Macro Floorplanning QUBO into an Ising Hamiltonian:
  H = sum_i h_i Z_i + sum_{i < j} J_{ij} Z_i Z_j
Constructs QAOA Ansatz circuits (Cost Hamiltonian U_C(gamma) and Mixer U_B(beta)).
"""

import math
from typing import Dict, Tuple, List

def qubo_to_ising(Q: Dict[Tuple[int, int], float], constant: float, num_vars: int):
    """
    Transforms binary variables q_i in {0, 1} to Pauli-Z spin variables s_i in {-1, 1}:
      q_i = (1 - Z_i) / 2
    Yields:
      H_ising = offset + sum_i h_i Z_i + sum_{i < j} J_{ij} Z_i Z_j
    """
    h = [0.0] * num_vars
    J = {}
    offset = constant

    for (i, j), q_val in Q.items():
        if i == j:
            # q_i = (1 - Z_i) / 2
            offset += q_val / 2.0
            h[i] -= q_val / 2.0
        else:
            # q_i * q_j = (1 - Z_i - Z_j + Z_i * Z_j) / 4
            offset += q_val / 4.0
            h[i] -= q_val / 4.0
            h[j] -= q_val / 4.0
            low, high = min(i, j), max(i, j)
            J[(low, high)] = J.get((low, high), 0.0) + (q_val / 4.0)

    return h, J, offset

def generate_qiskit_qaoa_code(num_qubits: int, h: List[float], J: Dict[Tuple[int, int], float], p: int = 1) -> str:
    """
    Generates runnable Qiskit Python code for a depth-p QAOA circuit.
    """
    code = f'''# Auto-generated QAOA Circuit for Quantum Floorplanning
from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
import numpy as np

# Number of qubits representing discrete placement sites
num_qubits = {num_qubits}
qc = QuantumCircuit(num_qubits)

# 1. Initialize uniform superposition: |+>^(n)
qc.h(range(num_qubits))
qc.barrier()

# QAOA Parameters
gamma = Parameter("gamma")
beta = Parameter("beta")

# 2. Cost Hamiltonian unitary U_C(gamma) = exp(-i * gamma * H_C)
# Single-qubit Pauli-Z rotations: Rz(2 * gamma * h_i)
'''
    for i, hi in enumerate(h):
        if abs(hi) > 1e-4:
            code += f'qc.rz(2 * gamma * {hi:.4f}, {i})\n'

    code += '\n# Two-qubit interaction ZZ gates: Rzz(2 * gamma * J_ij)\n'
    for (i, j), Jij in J.items():
        if abs(Jij) > 1e-4:
            code += f'qc.rzz(2 * gamma * {Jij:.4f}, {i}, {j})\n'

    code += '''qc.barrier()

# 3. Mixer Hamiltonian unitary U_B(beta) = exp(-i * beta * H_B)
# Rx(2 * beta) on all qubits
for q in range(num_qubits):
    qc.rx(2 * beta, q)

qc.measure_all()
print(f"QAOA Circuit constructed with {num_qubits} qubits and {qc.depth()} gate depth.")
'''
    return code

if __name__ == "__main__":
    # Test on a compact 4-variable toy subproblem for circuit synthesis demonstration
    Q_toy = {
        (0, 0): -50.0,
        (1, 1): -50.0,
        (0, 1): 100.0,
        (2, 2): -50.0,
        (3, 3): -50.0,
        (2, 3): 100.0,
        (0, 2): 15.0, # wirelength
        (1, 3): 35.0  # wirelength
    }
    h, J, offset = qubo_to_ising(Q_toy, constant=100.0, num_vars=4)
    print("=== ISING HAMILTONIAN TERMS ===")
    print(f"Offset: {offset:.2f}")
    print("Linear Z terms (h):", [round(x, 2) for x in h])
    print("Quadratic ZZ terms (J):", {k: round(v, 2) for k, v in J.items()})
    
    code = generate_qiskit_qaoa_code(4, h, J, p=1)
    with open("qaoa_circuit_sample.py", "w") as f:
        f.write(code)
    print("\nGenerated Qiskit QAOA code saved to 'qaoa_circuit_sample.py'.")

