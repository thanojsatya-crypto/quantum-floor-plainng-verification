# Auto-generated QAOA Circuit for Quantum Floorplanning
from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
import numpy as np

# Number of qubits representing discrete placement sites
num_qubits = 4
qc = QuantumCircuit(num_qubits)

# 1. Initialize uniform superposition: |+>^(n)
qc.h(range(num_qubits))
qc.barrier()

# QAOA Parameters
gamma = Parameter("gamma")
beta = Parameter("beta")

# 2. Cost Hamiltonian unitary U_C(gamma) = exp(-i * gamma * H_C)
# Single-qubit Pauli-Z rotations: Rz(2 * gamma * h_i)
qc.rz(2 * gamma * -3.7500, 0)
qc.rz(2 * gamma * -8.7500, 1)
qc.rz(2 * gamma * -3.7500, 2)
qc.rz(2 * gamma * -8.7500, 3)

# Two-qubit interaction ZZ gates: Rzz(2 * gamma * J_ij)
qc.rzz(2 * gamma * 25.0000, 0, 1)
qc.rzz(2 * gamma * 25.0000, 2, 3)
qc.rzz(2 * gamma * 3.7500, 0, 2)
qc.rzz(2 * gamma * 8.7500, 1, 3)
qc.barrier()

# 3. Mixer Hamiltonian unitary U_B(beta) = exp(-i * beta * H_B)
# Rx(2 * beta) on all qubits
for q in range(num_qubits):
    qc.rx(2 * beta, q)

qc.measure_all()
print(f"QAOA Circuit constructed with {num_qubits} qubits and {qc.depth()} gate depth.")
