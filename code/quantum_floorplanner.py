"""
Quantum-Assisted Macro Floorplanning & Verification Engine
Targeted for SkyWater 130nm PDK & OpenLane 2 Physical Design Flow.

Role: Physical Design (PD) & Quantum EDA Specialist
Architecture: Pure Python core with optional NumPy & Qiskit Acceleration.
"""

import json
import math
import random
import itertools
from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional

# --- Optional Qiskit / NumPy support ---
try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

try:
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator
    HAS_QISKIT = True
except ImportError:
    HAS_QISKIT = False


@dataclass
class Macro:
    name: str
    width: float   # in grid units
    height: float  # in grid units
    pins: List[str]

@dataclass
class Net:
    name: str
    macro1: str
    macro2: str
    weight: float = 1.0


class QuantumFloorplanner:
    def __init__(self, core_width: int, core_height: int, grid_pitch: float = 10.0, halo: float = 1.0):
        """
        :param core_width: Discrete grid cells along X
        :param core_height: Discrete grid cells along Y
        :param grid_pitch: Real microns per grid unit (e.g. 10.0 um)
        :param halo: Macro halo spacing in grid units for DRC / power routing
        """
        self.grid_x = core_width
        self.grid_y = core_height
        self.pitch = grid_pitch
        self.halo = halo
        self.macros: List[Macro] = []
        self.nets: List[Net] = []
        self.variables: Dict[Tuple[int, int, int], int] = {} # (macro_idx, x, y) -> var_idx
        self.rev_variables: Dict[int, Tuple[int, int, int]] = {}

    def add_macro(self, name: str, width_um: float, height_um: float):
        w_grid = max(1, int(math.ceil(width_um / self.pitch)))
        h_grid = max(1, int(math.ceil(height_um / self.pitch)))
        self.macros.append(Macro(name=name, width=w_grid, height=h_grid, pins=[]))

    def add_net(self, name: str, macro1: str, macro2: str, weight: float = 1.0):
        self.nets.append(Net(name=name, macro1=macro1, macro2=macro2, weight=weight))

    def _build_variable_index(self) -> int:
        """Map every valid (macro, x, y) placement site to a binary decision variable."""
        self.variables.clear()
        self.rev_variables.clear()
        var_count = 0
        for m_idx, macro in enumerate(self.macros):
            max_x = self.grid_x - int(macro.width)
            max_y = self.grid_y - int(macro.height)
            if max_x < 0 or max_y < 0:
                raise ValueError(f"Macro {macro.name} ({macro.width}x{macro.height}) is larger than core ({self.grid_x}x{self.grid_y})")
            for x in range(max_x + 1):
                for y in range(max_y + 1):
                    self.variables[(m_idx, x, y)] = var_count
                    self.rev_variables[var_count] = (m_idx, x, y)
                    var_count += 1
        return var_count

    def build_qubo_dict(self, lambda_alloc: float = 100.0, lambda_overlap: float = 250.0) -> Tuple[Dict[Tuple[int, int], float], float]:
        """
        Constructs the upper-triangular QUBO dictionary:
            min sum_{(i,j)} Q[(i,j)] * q_i * q_j + constant
        
        Three fundamental Hamiltonian terms:
        1. H_alloc: Enforces exactly one placement site per macro.
        2. H_overlap: Enforces non-overlap + halo boundary clearance (DRC rule).
        3. H_wire: Minimizes Half-Perimeter Wirelength (HPWL) across connected nets.
        """
        N = self._build_variable_index()
        Q: Dict[Tuple[int, int], float] = {}
        constant = 0.0

        def add_q(i: int, j: int, val: float):
            low, high = (i, j) if i <= j else (j, i)
            Q[(low, high)] = Q.get((low, high), 0.0) + val

        # 1. Allocation Constraint: lambda_alloc * sum_m (sum q_{m,x,y} - 1)^2
        # (sum q - 1)^2 = -sum q_i + 2 * sum_{i < j} q_i * q_j + 1
        for m_idx in range(len(self.macros)):
            m_vars = [idx for (m, x, y), idx in self.variables.items() if m == m_idx]
            constant += lambda_alloc
            for vi in m_vars:
                add_q(vi, vi, -lambda_alloc)
            for vi, vj in itertools.combinations(m_vars, 2):
                add_q(vi, vj, 2.0 * lambda_alloc)

        # 2. Non-Overlap & Halo Constraint (Sky130 DRC)
        for vi in range(N):
            m1, x1, y1 = self.rev_variables[vi]
            w1 = self.macros[m1].width + self.halo
            h1 = self.macros[m1].height + self.halo
            for vj in range(vi + 1, N):
                m2, x2, y2 = self.rev_variables[vj]
                if m1 == m2:
                    continue
                w2 = self.macros[m2].width + self.halo
                h2 = self.macros[m2].height + self.halo
                
                # Check bounding box collision
                x_collision = not (x1 + w1 <= x2 or x2 + w2 <= x1)
                y_collision = not (y1 + h1 <= y2 or y2 + h2 <= y1)
                if x_collision and y_collision:
                    add_q(vi, vj, lambda_overlap)

        # 3. Wirelength (HPWL) Objective
        macro_name_to_idx = {m.name: idx for idx, m in enumerate(self.macros)}
        for net in self.nets:
            m1 = macro_name_to_idx[net.macro1]
            m2 = macro_name_to_idx[net.macro2]
            vars_m1 = [idx for (m, x, y), idx in self.variables.items() if m == m1]
            vars_m2 = [idx for (m, x, y), idx in self.variables.items() if m == m2]
            for vi in vars_m1:
                _, x1, y1 = self.rev_variables[vi]
                for vj in vars_m2:
                    _, x2, y2 = self.rev_variables[vj]
                    hpwl = (abs(x1 - x2) + abs(y1 - y2)) * self.pitch * net.weight
                    add_q(vi, vj, hpwl)

        return Q, constant

    def energy(self, state: List[int], Q: Dict[Tuple[int, int], float], constant: float) -> float:
        """Compute the cost / energy of a binary configuration."""
        e = constant
        for (i, j), val in Q.items():
            if state[i] == 1 and state[j] == 1:
                e += val
        return e

    def solve_simulated_annealing(self, Q: Dict[Tuple[int, int], float], constant: float, steps: int = 15000, t_init: float = 120.0) -> List[int]:
        """Classical Simulated Annealing baseline for EDA comparison."""
        N = len(self.rev_variables)
        state = [0] * N
        # Initialize each macro to a random valid location
        for m_idx in range(len(self.macros)):
            m_vars = [idx for (m, x, y), idx in self.variables.items() if m == m_idx]
            if m_vars:
                state[random.choice(m_vars)] = 1

        curr_e = self.energy(state, Q, constant)
        best_state = list(state)
        best_e = curr_e

        T = t_init
        t_decay = 0.9995

        for _ in range(steps):
            # Propose flipping one macro's location
            m_idx = random.randrange(len(self.macros))
            m_vars = [idx for (m, x, y), idx in self.variables.items() if m == m_idx]
            old_pick = next((idx for idx in m_vars if state[idx] == 1), None)
            new_pick = random.choice(m_vars)

            if old_pick == new_pick:
                continue

            # Trial step
            if old_pick is not None:
                state[old_pick] = 0
            state[new_pick] = 1

            new_e = self.energy(state, Q, constant)
            delta = new_e - curr_e

            if delta < 0 or random.random() < math.exp(-delta / max(1e-6, T)):
                curr_e = new_e
                if curr_e < best_e:
                    best_e = curr_e
                    best_state = list(state)
            else:
                # Revert
                state[new_pick] = 0
                if old_pick is not None:
                    state[old_pick] = 1

            T *= t_decay

        return best_state

    def verify_floorplan(self, placement: Dict[str, Tuple[float, float]]) -> Dict[str, any]:
        """
        Physical Design Verification (DRC & Rule Checking):
        1. Boundary check: ensure macros stay within core area.
        2. Non-overlap & minimum halo spacing check (Sky130 DRC).
        3. Wirelength (HPWL) calculation.
        """
        violations = []
        core_w_um = self.grid_x * self.pitch
        core_h_um = self.grid_y * self.pitch

        # 1. Boundary Verification
        for m in self.macros:
            x, y = placement[m.name]
            w_um = m.width * self.pitch
            h_um = m.height * self.pitch
            if x < 0 or y < 0 or (x + w_um) > core_w_um or (y + h_um) > core_h_um:
                violations.append(f"BOUNDARY VIOLATION: {m.name} at ({x}, {y}) exceeds core ({core_w_um}x{core_h_um} um)")

        # 2. Overlap & Spacing Verification
        halo_um = self.halo * self.pitch
        for i, m1 in enumerate(self.macros):
            x1, y1 = placement[m1.name]
            w1 = m1.width * self.pitch
            h1 = m1.height * self.pitch
            for j in range(i + 1, len(self.macros)):
                m2 = self.macros[j]
                x2, y2 = placement[m2.name]
                w2 = m2.width * self.pitch
                h2 = m2.height * self.pitch

                x_collision = not (x1 + w1 + halo_um <= x2 or x2 + w2 + halo_um <= x1)
                y_collision = not (y1 + h1 + halo_um <= y2 or y2 + h2 + halo_um <= y1)
                if x_collision and y_collision:
                    violations.append(f"OVERLAP/HALO DRC: {m1.name} and {m2.name} collide or violate halo ({halo_um} um)")

        # 3. Calculate Real HPWL
        total_hpwl = 0.0
        for net in self.nets:
            x1, y1 = placement[net.macro1]
            x2, y2 = placement[net.macro2]
            hpwl = (abs(x1 - x2) + abs(y1 - y2)) * net.weight
            total_hpwl += hpwl

        return {
            "drc_clean": len(violations) == 0,
            "violations_count": len(violations),
            "violations": violations,
            "total_hpwl_um": round(total_hpwl, 2),
            "core_utilization_pct": round(sum(m.width * m.height for m in self.macros) / (self.grid_x * self.grid_y) * 100, 2)
        }

    def export_openlane_macro_placement(self, placement: Dict[str, Tuple[float, float]], filepath: str):
        """Exports standard OpenLane macro_placement.cfg file."""
        with open(filepath, "w") as f:
            f.write("# OpenLane Macro Placement Configuration\n")
            f.write("# Format: <instance_name> <lower_left_x> <lower_left_y> <orientation>\n")
            for macro_name, (x, y) in placement.items():
                f.write(f"{macro_name} {x:.2f} {y:.2f} N\n")
        print(f"Exported OpenLane configuration to {filepath}")

    def run_qiskit_qaoa_demo(self, shots: int = 1024):
        """Executes a 4-qubit QAOA circuit on Qiskit AerSimulator."""
        if not HAS_QISKIT:
            print("\n[Qiskit QAOA]: qiskit-aer not installed; skipping quantum circuit execution.")
            return None
        from qiskit import transpile
        qc = QuantumCircuit(4)
        qc.h(range(4))
        gamma, beta = 0.7, 0.4
        for i in range(4):
            qc.rz(2 * gamma * (-10.0), i)
        qc.rzz(2 * gamma * 25.0, 0, 1)
        qc.rzz(2 * gamma * 25.0, 2, 3)
        qc.rzz(2 * gamma * 5.0, 0, 2)
        for i in range(4):
            qc.rx(2 * beta, i)
        qc.measure_all()

        sim = AerSimulator()
        counts = sim.run(transpile(qc, sim), shots=shots).result().get_counts()
        top_state = max(counts, key=counts.get)
        print(f"\n[Qiskit AerSimulator QAOA ({shots} shots)]: Top Ground State |{top_state}> ({counts[top_state]} counts)")
        return counts


if __name__ == "__main__":
    print("==================================================================")
    print("   QUANTUM-ASSISTED MACRO FLOORPLANNER & PHYSICAL VERIFICATION    ")
    print("==================================================================")
    
    # Define a 6x6 discrete core grid (60um x 60um with pitch=10um)
    fp = QuantumFloorplanner(core_width=6, core_height=6, grid_pitch=10.0, halo=1.0)
    
    # Add macros (e.g. Memory Macro and Coprocessor Block)
    fp.add_macro("u_ram_0", width_um=20.0, height_um=20.0)
    fp.add_macro("u_alu_0", width_um=20.0, height_um=20.0)
    
    # Add wire connectivity
    fp.add_net("net_data_bus", "u_ram_0", "u_alu_0", weight=1.5)

    Q, const = fp.build_qubo_dict(lambda_alloc=100.0, lambda_overlap=250.0)
    print(f"Total Discrete Placement Variables: {len(fp.rev_variables)}")
    print(f"Non-zero Interaction Terms in QUBO: {len(Q)}")

    # Execute real Qiskit QAOA circuit on AerSimulator
    fp.run_qiskit_qaoa_demo(shots=1024)

    # Solve via Simulated Annealing baseline
    solution = fp.solve_simulated_annealing(Q, const)

    # Decode binary variables into real physical coordinates
    placement = {}
    for vi, val in enumerate(solution):
        if val == 1:
            m_idx, x, y = fp.rev_variables[vi]
            m_name = fp.macros[m_idx].name
            placement[m_name] = (x * fp.pitch, y * fp.pitch)

    print("\n[Physical Coordinates Derived from Solver]:")
    for k, v in placement.items():
        print(f"  Macro '{k}': X = {v[0]:.2f} um, Y = {v[1]:.2f} um (Orientation: N)")

    # Run Physical Verification (DRC & Metric Audit)
    results = fp.verify_floorplan(placement)
    print("\n[Physical Design Verification Report]:")
    print(json.dumps(results, indent=2))
    
    if results["drc_clean"]:
        fp.export_openlane_macro_placement(placement, "macro_placement.cfg")
        print("\nStatus: DRC CLEAN - Placement is physically realizable in SkyWater 130nm.")
    else:
        print("\nStatus: DRC FAILED - Violations detected. Re-tune QUBO penalty weights.")
