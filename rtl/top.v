`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// top : Nexys A7-100T top level
//
//   Buttons : BTNU up, BTND down, BTNC select, BTNL back, BTNR emergency
//
//   LEDs    : [2:0]   message index
//             [4:3]   category
//             [6:5]   FSM state
//             [7]     message active (MSG_VIEW or EMERGENCY)
//             [12:8]  debounced buttons {BTNR, BTNL, BTNC, BTNU, BTND}
//             [14:13] unused (off)
//             [15]    emergency
//
//   7-seg   : digit 3 = FSM state, digit 2 = blank,
//             digits 1..0 = message ID (category, index)
//-----------------------------------------------------------------------------
module top #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000,  // 10 ms at 100 MHz
    parameter integer SCAN_BITS       = 19          // display refresh divider
) (
    input  wire        CLK100MHZ,
    input  wire        CPU_RESETN,   // active-low reset button

    input  wire        BTNC,
    input  wire        BTNU,
    input  wire        BTNL,
    input  wire        BTNR,
    input  wire        BTND,

    output wire [15:0] LED,

    output reg         CA, CB, CC, CD, CE, CF, CG,  // segments, active low
    output wire        DP,                          // decimal point, active low
    output reg  [7:0]  AN                           // digit enables, active low
);

    //-------------------------------------------------------------------------
    // Reset: asynchronous assertion, synchronous release
    //-------------------------------------------------------------------------
    (* ASYNC_REG = "TRUE" *) reg rst_meta;
    (* ASYNC_REG = "TRUE" *) reg rst_n;

    always @(posedge CLK100MHZ or negedge CPU_RESETN) begin
        if (!CPU_RESETN) begin
            rst_meta <= 1'b0;
            rst_n    <= 1'b0;
        end else begin
            rst_meta <= 1'b1;
            rst_n    <= rst_meta;
        end
    end

    //-------------------------------------------------------------------------
    // Button debouncers
    //-------------------------------------------------------------------------
    wire [4:0] btn_raw = {BTNR, BTNL, BTNC, BTNU, BTND};
    wire [4:0] btn_db;

    genvar i;
    generate
        for (i = 0; i < 5; i = i + 1) begin : g_debounce
            debouncer #(
                .DEBOUNCE_CYCLES (DEBOUNCE_CYCLES)
            ) u_debouncer (
                .clk       (CLK100MHZ),
                .rst_n     (rst_n),
                .noisy_in  (btn_raw[i]),
                .clean_out (btn_db[i])
            );
        end
    endgenerate

    //-------------------------------------------------------------------------
    // Menu FSM and message ROM
    //-------------------------------------------------------------------------
    wire [1:0] state;
    wire [1:0] category;
    wire [2:0] msg_index;
    wire       msg_active;
    wire       emergency_active;

    comm_fsm u_comm_fsm (
        .clk              (CLK100MHZ),
        .rst_n            (rst_n),
        .btn_up           (btn_db[1]),
        .btn_down         (btn_db[0]),
        .btn_select       (btn_db[2]),
        .btn_back         (btn_db[3]),
        .btn_emergency    (btn_db[4]),
        .state            (state),
        .category         (category),
        .msg_index        (msg_index),
        .msg_active       (msg_active),
        .emergency_active (emergency_active)
    );

    wire [7:0]   msg_id;
    wire [127:0] msg_text;   // not displayed yet; for a future LCD/UART/audio
    wire         msg_valid;

    message_mem u_message_mem (
        .category  (category),
        .msg_index (msg_index),
        .msg_id    (msg_id),
        .msg_text  (msg_text),
        .msg_valid (msg_valid)
    );

    //-------------------------------------------------------------------------
    // LED debug outputs
    //-------------------------------------------------------------------------
    assign LED = {emergency_active, 2'b00, btn_db,
                  msg_active, state, category, msg_index};

    //-------------------------------------------------------------------------
    // 7-segment display (4 digits, time multiplexed)
    //-------------------------------------------------------------------------
    reg [SCAN_BITS-1:0] scan_count;

    always @(posedge CLK100MHZ or negedge rst_n) begin
        if (!rst_n) scan_count <= {SCAN_BITS{1'b0}};
        else        scan_count <= scan_count + 1'b1;
    end

    wire [1:0] digit_sel = scan_count[SCAN_BITS-1 -: 2];

    reg [3:0] digit_value;

    always @* begin
        AN          = 8'hFF;
        digit_value = 4'h0;
        case (digit_sel)
            2'd0: begin AN[0] = 1'b0; digit_value = msg_id[3:0];   end
            2'd1: begin AN[1] = 1'b0; digit_value = msg_id[7:4];   end
            2'd2: begin /* blank */                                end
            2'd3: begin AN[3] = 1'b0; digit_value = {2'b00, state}; end
        endcase
    end

    // Hex to segments, order {CA, CB, CC, CD, CE, CF, CG}, active low
    always @* begin
        case (digit_value)
            4'h0: {CA, CB, CC, CD, CE, CF, CG} = 7'b0000001;
            4'h1: {CA, CB, CC, CD, CE, CF, CG} = 7'b1001111;
            4'h2: {CA, CB, CC, CD, CE, CF, CG} = 7'b0010010;
            4'h3: {CA, CB, CC, CD, CE, CF, CG} = 7'b0000110;
            4'h4: {CA, CB, CC, CD, CE, CF, CG} = 7'b1001100;
            4'h5: {CA, CB, CC, CD, CE, CF, CG} = 7'b0100100;
            4'h6: {CA, CB, CC, CD, CE, CF, CG} = 7'b0100000;
            4'h7: {CA, CB, CC, CD, CE, CF, CG} = 7'b0001111;
            4'h8: {CA, CB, CC, CD, CE, CF, CG} = 7'b0000000;
            4'h9: {CA, CB, CC, CD, CE, CF, CG} = 7'b0000100;
            4'hA: {CA, CB, CC, CD, CE, CF, CG} = 7'b0001000;
            4'hB: {CA, CB, CC, CD, CE, CF, CG} = 7'b1100000;
            4'hC: {CA, CB, CC, CD, CE, CF, CG} = 7'b0110001;
            4'hD: {CA, CB, CC, CD, CE, CF, CG} = 7'b1000010;
            4'hE: {CA, CB, CC, CD, CE, CF, CG} = 7'b0110000;
            4'hF: {CA, CB, CC, CD, CE, CF, CG} = 7'b0111000;
        endcase
    end

    assign DP = 1'b1;   // off

endmodule

`default_nettype wire
