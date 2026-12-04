`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// top : Nexys A7-100T top level
//
//   Buttons (active high):
//     BTNU up, BTND down, BTNC select, BTNL back, BTNR emergency
//   CPU_RESETN: active low
//
//   LEDs (active high):
//     [4:0]   message ID (binary, 0..23)
//     [6:5]   category ID
//     [8:7]   FSM state
//     [9]     message confirmed
//     [14:10] debounced buttons {BTNR, BTNL, BTNC, BTNU, BTND}
//     [15]    emergency
//
//   7-segment (segments and anodes active low):
//     digit 3 = FSM state, digit 2 = blank,
//     digits 1..0 = message ID in decimal (00..23)
//-----------------------------------------------------------------------------
module top #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000,  // 10 ms at 100 MHz
    parameter integer SCAN_BITS       = 19          // about 5.2 ms per frame
) (
    input  wire        CLK100MHZ,
    input  wire        CPU_RESETN,

    input  wire        BTNC,
    input  wire        BTNU,
    input  wire        BTNL,
    input  wire        BTNR,
    input  wire        BTND,

    output wire [15:0] LED,

    output wire        CA, CB, CC, CD, CE, CF, CG,
    output wire        DP,
    output reg  [7:0]  AN
);

    //-------------------------------------------------------------------------
    // Synchronize the reset button; rst_n is used as a synchronous reset
    //-------------------------------------------------------------------------
    (* ASYNC_REG = "TRUE" *) reg rst_meta;
    (* ASYNC_REG = "TRUE" *) reg rst_n;

    always @(posedge CLK100MHZ) begin
        rst_meta <= CPU_RESETN;
        rst_n    <= rst_meta;
    end

    //-------------------------------------------------------------------------
    // Button debouncers
    //-------------------------------------------------------------------------
    wire [4:0] btn_raw = {BTNR, BTNL, BTNC, BTNU, BTND};
    wire [4:0] btn_clean;

    genvar i;
    generate
        for (i = 0; i < 5; i = i + 1) begin : g_debounce
            debouncer #(
                .DEBOUNCE_CYCLES (DEBOUNCE_CYCLES)
            ) u_debouncer (
                .clk       (CLK100MHZ),
                .rst_n     (rst_n),
                .noisy_btn (btn_raw[i]),
                .clean_btn (btn_clean[i])
            );
        end
    endgenerate

    //-------------------------------------------------------------------------
    // Menu FSM and message ROM
    //-------------------------------------------------------------------------
    wire [1:0] state;
    wire [1:0] cat_id;
    wire [4:0] msg_id;
    wire       msg_confirmed;
    wire       emergency_active;

    comm_fsm u_comm_fsm (
        .clk              (CLK100MHZ),
        .rst_n            (rst_n),
        .btn_up           (btn_clean[1]),
        .btn_down         (btn_clean[0]),
        .btn_select       (btn_clean[2]),
        .btn_back         (btn_clean[3]),
        .btn_emergency    (btn_clean[4]),
        .state            (state),
        .cat_id           (cat_id),
        .msg_id           (msg_id),
        .msg_confirmed    (msg_confirmed),
        .emergency_active (emergency_active)
    );

    // These outputs are not shown on the board yet (for a future LCD/UART/
    // audio stage), so synthesis will trim them.
    wire [1:0]   mem_category_id;
    wire [31:0]  cat_name_code;
    wire [127:0] msg_text;
    wire         is_emergency;
    wire         msg_valid;

    message_mem u_message_mem (
        .msg_id        (msg_id),
        .category_id   (mem_category_id),
        .cat_name_code (cat_name_code),
        .msg_text      (msg_text),
        .is_emergency  (is_emergency),
        .msg_valid     (msg_valid)
    );

    //-------------------------------------------------------------------------
    // LED outputs
    //-------------------------------------------------------------------------
    assign LED = {emergency_active, btn_clean, msg_confirmed,
                  state, cat_id, msg_id};

    //-------------------------------------------------------------------------
    // 7-segment display: 4 digits, time multiplexed
    //-------------------------------------------------------------------------
    reg [SCAN_BITS-1:0] scan_count;

    always @(posedge CLK100MHZ) begin
        if (!rst_n) scan_count <= {SCAN_BITS{1'b0}};
        else        scan_count <= scan_count + 1'b1;
    end

    wire [1:0] digit_sel = scan_count[SCAN_BITS-1 -: 2];

    // Message ID (0..23) to two decimal digits
    reg [3:0] id_tens;
    reg [4:0] id_ones;

    always @* begin
        if (msg_id >= 5'd20) begin
            id_tens = 4'd2;
            id_ones = msg_id - 5'd20;
        end else if (msg_id >= 5'd10) begin
            id_tens = 4'd1;
            id_ones = msg_id - 5'd10;
        end else begin
            id_tens = 4'd0;
            id_ones = msg_id;
        end
    end

    reg [3:0] digit_value;

    always @* begin
        AN          = 8'hFF;       // all digits off
        digit_value = 4'd0;
        case (digit_sel)
            2'd0:    begin AN[0] = 1'b0; digit_value = id_ones[3:0];  end
            2'd1:    begin AN[1] = 1'b0; digit_value = id_tens;       end
            2'd3:    begin AN[3] = 1'b0; digit_value = {2'b00, state}; end
            default: begin /* digit 2 blank */                        end
        endcase
    end

    // Decimal to segments, order {CA..CG}, 0 = segment lit
    reg [6:0] seg;

    always @* begin
        case (digit_value)
            4'd0:    seg = 7'b0000001;
            4'd1:    seg = 7'b1001111;
            4'd2:    seg = 7'b0010010;
            4'd3:    seg = 7'b0000110;
            4'd4:    seg = 7'b1001100;
            4'd5:    seg = 7'b0100100;
            4'd6:    seg = 7'b0100000;
            4'd7:    seg = 7'b0001111;
            4'd8:    seg = 7'b0000000;
            4'd9:    seg = 7'b0000100;
            default: seg = 7'b1111111;
        endcase
    end

    assign {CA, CB, CC, CD, CE, CF, CG} = seg;
    assign DP = 1'b1;   // off

endmodule

`default_nettype wire
