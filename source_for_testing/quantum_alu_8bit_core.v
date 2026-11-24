// ============================================================================
// Module Name: quantum_alu_8bit_core
// Description: Multi-Block 8-Bit Quantum/Classical Arithmetic Logic Unit (ALU)
// Hierarchy:   3 Distinct Sub-Blocks for Physical Macro Floorplanning:
//              1. u_arith_unit : 8-bit Add / Subtract with Carry Generation
//              2. u_logic_unit : 8-bit Bitwise AND, OR, XOR, Quantum Phase Mask
//              3. u_mux_flags  : Output Multiplexer and Zero / Overflow Flags
// Process:     Pure Combinational Verilog for SkyWater 130nm ASIC Flow
// ============================================================================

// --- Sub-Block 1: 8-Bit Arithmetic Unit (Add / Sub) ---
module sub_arith_unit_8bit (
    input  wire [7:0] a,
    input  wire [7:0] b,
    input  wire       sub_ctrl,
    output wire [7:0] sum,
    output wire       cout
);
    wire [8:0] b_inv = sub_ctrl ? {1'b0, ~b} + 9'd1 : {1'b0, b};
    wire [8:0] full_res = {1'b0, a} + b_inv;
    assign sum  = full_res[7:0];
    assign cout = full_res[8];
endmodule

// --- Sub-Block 2: 8-Bit Quantum Logic Unit (Bitwise & Quantum Oracle Ops) ---
module sub_logic_unit_8bit (
    input  wire [7:0] a,
    input  wire [7:0] b,
    input  wire [1:0] mode, // 00: AND, 01: OR, 10: XOR, 11: Quantum Phase Flip (A ^ ~B)
    output reg  [7:0] logic_out
);
    always @(*) begin
        case (mode)
            2'b00: logic_out = a & b;
            2'b01: logic_out = a | b;
            2'b10: logic_out = a ^ b;
            2'b11: logic_out = a ^ (~b);
        endcase
    end
endmodule

// --- Sub-Block 3: Multiplexer & Flag Generator ---
module sub_mux_flags_8bit (
    input  wire [7:0] arith_res,
    input  wire [7:0] logic_res,
    input  wire       sel_logic,
    output wire [7:0] final_res,
    output wire       zero_flag
);
    assign final_res = sel_logic ? logic_res : arith_res;
    assign zero_flag = (final_res == 8'h00);
endmodule

// --- Top-Level Physical Core Module ---
module quantum_alu_8bit_core (
    input  wire [7:0] a,
    input  wire [7:0] b,
    input  wire [2:0] opcode,  // [2]: 0=Arith, 1=Logic; [1:0]: sub-op
    output wire [7:0] alu_out,
    output wire       carry_flag,
    output wire       zero_flag
);

    wire [7:0] arith_res;
    wire       arith_cout;
    wire [7:0] logic_res;

    // Macro Instance 1
    sub_arith_unit_8bit u_arith_unit (
        .a(a),
        .b(b),
        .sub_ctrl(opcode[0]),
        .sum(arith_res),
        .cout(arith_cout)
    );

    // Macro Instance 2
    sub_logic_unit_8bit u_logic_unit (
        .a(a),
        .b(b),
        .mode(opcode[1:0]),
        .logic_out(logic_res)
    );

    // Macro Instance 3
    sub_mux_flags_8bit u_mux_flags (
        .arith_res(arith_res),
        .logic_res(logic_res),
        .sel_logic(opcode[2]),
        .final_res(alu_out),
        .zero_flag(zero_flag)
    );

    assign carry_flag = (~opcode[2]) & arith_cout;

endmodule

