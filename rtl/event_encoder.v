`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// event_encoder
//   Collects FPGA->PC events (protocol v2 §4) and hands them to frame_tx in
//   priority order:
//     EMERGENCY > SELECT/BACK > ACK > CURSOR > SWITCH > IDLE/legacy
//               > PREDICT_RESULT > HEARTBEAT
//
//   Storage (words are {TYPE, B1, B2, B3}):
//     EMERGENCY     4-deep FIFO  (never dropped in practice, see below)
//     SELECT/BACK   4-deep FIFO  (shared, keeps their order)
//     ACK           4-deep FIFO
//     CURSOR        1 slot, a newer CURSOR overwrites a pending one
//     SWITCH        4-deep FIFO
//     IDLE          1 slot
//     LEGACY_SPEAK  1 slot
//     LEGACY_STATE  1 slot, overwritten (display only)
//     PREDICT       1 slot
//     HEARTBEAT     flag set every HB_TICKS (1 s); built when sent
//   EMERGENCY/SELECT/BACK are produced at human speed (each puts the scan
//   engine into WAIT_PAGE) while one frame takes 0.52 ms at 115200 baud, so
//   the 4-deep FIFOs cannot fill in normal use. 'overflow' is a sticky debug
//   flag that would show if any FIFO ever refused a push.
//
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module event_encoder #(
    parameter integer HB_TICKS = 100
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        tick,

    // scan engine
    input  wire [7:0]  token,
    input  wire        cursor_ev,
    input  wire        cursor_level,
    input  wire [7:0]  cursor_idx,
    input  wire        select_ev,
    input  wire [7:0]  select_idx,
    input  wire        select_src,
    input  wire        back_ev,
    input  wire        back_src,
    input  wire        emerg_ev,
    input  wire        emerg_raised,
    input  wire [1:0]  emerg_src,
    input  wire        idle_ev,

    // command decoder
    input  wire        ack_ev,
    input  wire [7:0]  ack_type,
    input  wire [1:0]  ack_status,
    input  wire [7:0]  ack_echo,

    // switch classifier
    input  wire        sw_ev,
    input  wire [2:0]  sw_code,
    input  wire [15:0] sw_held,

    // standalone (legacy) path
    input  wire        speak_ev,
    input  wire [4:0]  speak_id,
    input  wire        speak_src,
    input  wire        lstate_ev,
    input  wire [1:0]  lstate,
    input  wire [1:0]  lcat,
    input  wire [4:0]  lmsg,

    // predictor
    input  wire        pred_ev,
    input  wire [23:0] pred_data,

    // heartbeat contents
    input  wire [4:0]  hb_flags,      // {sw_down (JA1), wait_page, emerg, paused, host}
    input  wire [8:0]  hb_period,     // 100 ms units, 0 = auto-advance off

    // to frame_tx
    output reg         fr_valid,
    output reg  [31:0] fr_data,
    input  wire        fr_ready,

    output wire        overflow
);

    localparam [7:0] T_HEARTBEAT = 8'h01, T_CURSOR = 8'h02, T_SELECT = 8'h03,
                     T_BACK = 8'h04, T_EMERGENCY = 8'h05, T_SWITCH = 8'h06,
                     T_ACK = 8'h07, T_SPEAK = 8'h08, T_PREDICT = 8'h09,
                     T_IDLE = 8'h0A, T_LSTATE = 8'h0B;
    localparam [7:0] PROTOCOL_VERSION = 8'd3;

    // HEARTBEAT B3: scan period saturated at 255
    wire [7:0] hb_period_sat = (hb_period > 9'd255) ? 8'd255 : hb_period[7:0];

    //-------------------------------------------------------------------------
    // Source selection codes
    //-------------------------------------------------------------------------
    localparam [3:0] SRC_NONE = 4'd0, SRC_EM = 4'd1, SRC_SB = 4'd2,
                     SRC_ACK = 4'd3, SRC_CUR = 4'd4, SRC_SW = 4'd5,
                     SRC_IDLE = 4'd6, SRC_SPEAK = 4'd7, SRC_LST = 4'd8,
                     SRC_PRED = 4'd9, SRC_HB = 4'd10;

    reg  [3:0] sel;
    wire       take = fr_valid & fr_ready;

    //-------------------------------------------------------------------------
    // FIFOs
    //-------------------------------------------------------------------------
    wire [31:0] em_dout, sb_dout, ack_dout, sw_dout;
    wire        em_empty, sb_empty, ack_empty, sw_empty;
    wire        em_full, sb_full, ack_full, sw_full;
    wire        em_ovf, sb_ovf, ack_ovf, sw_ovf;

    // SELECT and BACK are never produced on the same clock by scan_engine;
    // if they were, SELECT would be kept.
    wire [31:0] sb_word = select_ev
        ? {T_SELECT, token, select_idx, 7'd0, select_src}
        : {T_BACK,   token, 7'd0, back_src, 8'd0};

    sync_fifo #(.WIDTH (32), .AW (2)) u_em (
        .clk (clk), .rst_n (rst_n),
        .push (emerg_ev), .din ({T_EMERGENCY, 7'd0, emerg_raised, 6'd0, emerg_src, 8'd0}),
        .pop (take && sel == SRC_EM), .dout (em_dout),
        .empty (em_empty), .full (em_full), .overflow (em_ovf)
    );

    sync_fifo #(.WIDTH (32), .AW (2)) u_sb (
        .clk (clk), .rst_n (rst_n),
        .push (select_ev | back_ev), .din (sb_word),
        .pop (take && sel == SRC_SB), .dout (sb_dout),
        .empty (sb_empty), .full (sb_full), .overflow (sb_ovf)
    );

    sync_fifo #(.WIDTH (32), .AW (2)) u_ack (
        .clk (clk), .rst_n (rst_n),
        .push (ack_ev), .din ({T_ACK, ack_type, 6'd0, ack_status, ack_echo}),
        .pop (take && sel == SRC_ACK), .dout (ack_dout),
        .empty (ack_empty), .full (ack_full), .overflow (ack_ovf)
    );

    sync_fifo #(.WIDTH (32), .AW (2)) u_sw (
        .clk (clk), .rst_n (rst_n),
        .push (sw_ev), .din ({T_SWITCH, 5'd0, sw_code, sw_held}),
        .pop (take && sel == SRC_SW), .dout (sw_dout),
        .empty (sw_empty), .full (sw_full), .overflow (sw_ovf)
    );

    assign overflow = em_ovf | sb_ovf | ack_ovf | sw_ovf;

    //-------------------------------------------------------------------------
    // Single slots
    //-------------------------------------------------------------------------
    reg        cur_p, idle_p, speak_p, lst_p, pred_p, hb_p;
    reg [31:0] cur_w, idle_w, speak_w, lst_w, pred_w;
    reg [6:0]  hb_count;

    always @(posedge clk) begin
        if (!rst_n) begin
            cur_p <= 1'b0; idle_p <= 1'b0; speak_p <= 1'b0;
            lst_p <= 1'b0; pred_p <= 1'b0; hb_p <= 1'b0;
            cur_w <= 32'd0; idle_w <= 32'd0; speak_w <= 32'd0;
            lst_w <= 32'd0; pred_w <= 32'd0;
            hb_count <= 7'd0;
        end else begin
            // write wins over a pop on the same clock
            if (cursor_ev) begin
                cur_p <= 1'b1;
                cur_w <= {T_CURSOR, token, 7'd0, cursor_level, cursor_idx};
            end else if (take && sel == SRC_CUR) cur_p <= 1'b0;

            if (idle_ev) begin
                idle_p <= 1'b1;
                idle_w <= {T_IDLE, token, 16'd0};
            end else if (take && sel == SRC_IDLE) idle_p <= 1'b0;

            if (speak_ev) begin
                speak_p <= 1'b1;
                speak_w <= {T_SPEAK, 3'd0, speak_id, 7'd0, speak_src, 8'd0};
            end else if (take && sel == SRC_SPEAK) speak_p <= 1'b0;

            if (lstate_ev) begin
                lst_p <= 1'b1;
                lst_w <= {T_LSTATE, 6'd0, lstate, 6'd0, lcat, 3'd0, lmsg};
            end else if (take && sel == SRC_LST) lst_p <= 1'b0;

            if (pred_ev) begin
                pred_p <= 1'b1;
                pred_w <= {T_PREDICT, pred_data};
            end else if (take && sel == SRC_PRED) pred_p <= 1'b0;

            if (tick) begin
                if (hb_count == HB_TICKS - 1) begin
                    hb_count <= 7'd0;
                    hb_p     <= 1'b1;
                end else begin
                    hb_count <= hb_count + 7'd1;
                end
            end
            if (take && sel == SRC_HB) hb_p <= 1'b0;
        end
    end

    //-------------------------------------------------------------------------
    // Priority selection
    //-------------------------------------------------------------------------
    always @* begin
        sel      = SRC_NONE;
        fr_data  = 32'd0;
        if (!em_empty) begin
            sel = SRC_EM;    fr_data = em_dout;
        end else if (!sb_empty) begin
            sel = SRC_SB;    fr_data = sb_dout;
        end else if (!ack_empty) begin
            sel = SRC_ACK;   fr_data = ack_dout;
        end else if (cur_p) begin
            sel = SRC_CUR;   fr_data = cur_w;
        end else if (!sw_empty) begin
            sel = SRC_SW;    fr_data = sw_dout;
        end else if (idle_p) begin
            sel = SRC_IDLE;  fr_data = idle_w;
        end else if (speak_p) begin
            sel = SRC_SPEAK; fr_data = speak_w;
        end else if (lst_p) begin
            sel = SRC_LST;   fr_data = lst_w;
        end else if (pred_p) begin
            sel = SRC_PRED;  fr_data = pred_w;
        end else if (hb_p) begin
            sel = SRC_HB;
            fr_data = {T_HEARTBEAT, PROTOCOL_VERSION, 3'd0, hb_flags, hb_period_sat};
        end
        fr_valid = (sel != SRC_NONE);
    end

endmodule

`default_nettype wire
