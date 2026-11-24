// ============================================================================
// Module Name: quantum_sifter_core
// Description: Multi-Block Quantum Sifter & Phase Oracle Engine
// Hierarchy:   3 Distinct Sub-Blocks for Quantum Macro Floorplanning:
//              1. u_basis_matcher : Compares Alice and Bob measurement bases
//              2. u_phase_oracle  : Computes phase-flip oracle / qubit masking
//              3. u_syndrome_alu  : Parity generator and quantum error detection
// Process:     Pure Combinational Verilog for SkyWater 130nm ASIC Flow
// ============================================================================

// --- Sub-Block 1: Quantum Basis Matcher ---
module sub_basis_matcher (
    input  wire [1:0] a_basis,
    input  wire [1:0] b_basis,
    output wire [1:0] matched
);
    // Bitwise equality: 1 if Alice and Bob prepared & measured in same basis
    assign matched[0] = ~(a_basis[0] ^ b_basis[0]);
    assign matched[1] = ~(a_basis[1] ^ b_basis[1]);
endmodule

// --- Sub-Block 2: Quantum Phase / Sifting Oracle ---
module sub_phase_oracle (
    input  wire [1:0] qubits,
    input  wire [1:0] matched,
    input  wire [1:0] mask,
    output wire [1:0] sifted
);
    // Sifts valid qubits where bases matched, applied with oracle phase mask
    assign sifted[0] = (qubits[0] & matched[0]) ^ mask[0];
    assign sifted[1] = (qubits[1] & matched[1]) ^ mask[1];
endmodule

// --- Sub-Block 3: Syndrome & Parity Unit ---
module sub_syndrome_alu (
    input  wire [1:0] sifted,
    input  wire [1:0] matched,
    output wire [1:0] syndrome,
    output wire       parity
);
    // Parity and syndrome check for quantum bit-flip error identification
    assign syndrome[0] = sifted[0] ^ matched[0];
    assign syndrome[1] = sifted[1] ^ matched[1];
    assign parity      = sifted[0] ^ sifted[1] ^ syndrome[0] ^ syndrome[1];
endmodule

// --- Top-Level Physical Core Module ---
module quantum_sifter_core (
    input  wire [1:0] alice_basis,
    input  wire [1:0] bob_basis,
    input  wire [1:0] raw_qubits,
    input  wire [1:0] oracle_mask,
    output wire [1:0] sifted_key,
    output wire [1:0] basis_match,
    output wire [1:0] syndrome,
    output wire       parity_flag
);

    wire [1:0] int_match;
    wire [1:0] int_sifted;

    // Macro Instance 1
    sub_basis_matcher u_basis_matcher (
        .a_basis(alice_basis),
        .b_basis(bob_basis),
        .matched(int_match)
    );

    // Macro Instance 2
    sub_phase_oracle u_phase_oracle (
        .qubits(raw_qubits),
        .matched(int_match),
        .mask(oracle_mask),
        .sifted(int_sifted)
    );

    // Macro Instance 3
    sub_syndrome_alu u_syndrome_alu (
        .sifted(int_sifted),
        .matched(int_match),
        .syndrome(syndrome),
        .parity(parity_flag)
    );

    assign basis_match = int_match;
    assign sifted_key  = int_sifted;

endmodule

