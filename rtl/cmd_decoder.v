`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// cmd_decoder
//   Executes validated PC->FPGA frames (protocol v2 §5) and produces one ACK
//   per command: status 0 ok, 1 bad value, 2 bad state; B3 echoes command B1.
//
//   0x81 PING            ACK; keeps host mode alive (does not enter it)
//   0x82 SET_GROUP       idx 0..15, len 1..255 (start checked by SET_PAGE)
//   0x83 SET_PAGE        validated by the scan engine (chk_ok); on success
//                        commit and enter host mode
//   0x84 SET_SCAN        period {B1,B2}: 0 (auto-advance off) or 5..300,
//                        loops B3 1..9 (all or none)
//   0x85 SET_PRESS       accept 1..50, long 3..30, long+5 <= vlong <= 100
//   0x86 PAUSE           0/1
//   0x87 EMERGENCY_CLEAR always ok; the scan engine sends EMERGENCY(0, 2)
//   0x88 PREDICT_QUERY   index 0..63; status 2 if the predictor is absent
//   0x89 SET_MODE        0 standalone / 1 host
//   0x8A SET_DWELL       first-item dwell {B1,B2}: 5..450
//
//   Host mode: any valid frame restarts a HOST_TIMEOUT_TICKS (5 s) timer;
//   when it expires host mode ends (standalone) and PAUSE is cleared.
//   Leaving host mode (timeout or SET_MODE 0) also clears PAUSE.
//
//   All outputs are registered; command pulses last one clock.
//   Reset: synchronous, active low. Defaults per protocol v3 §5:
//   period 300, dwell 300, loops 3, accept 10, long 10, very long 30.
//-----------------------------------------------------------------------------
module cmd_decoder #(
    parameter integer HOST_TIMEOUT_TICKS = 500,
    parameter integer PREDICTOR_EN       = 1
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tick,

    input  wire       f_valid,
    input  wire [7:0] f_type,
    input  wire [7:0] f_b1,
    input  wire [7:0] f_b2,
    input  wire [7:0] f_b3,

    output reg        host_mode,
    output reg        paused,
    output reg  [8:0] scan_period,          // 100 ms units, 0 = off
    output reg  [8:0] dwell,                // 100 ms units
    output reg  [3:0] max_loops,
    output reg  [5:0] accept_t,
    output reg  [4:0] long_t,
    output reg  [6:0] vlong_t,

    output reg        grp_we,
    output reg  [3:0] grp_idx,
    output reg  [7:0] grp_start,
    output reg  [7:0] grp_len,

    output wire [7:0] chk_n,
    output wire [7:0] chk_g,
    input  wire       chk_ok,
    output reg        pg_commit,
    output reg  [7:0] pg_token,
    output reg  [7:0] pg_n,
    output reg  [4:0] pg_g,

    output reg        emerg_clear,
    output reg        pq_ev,
    output reg  [5:0] pq_addr,

    output reg        ack_ev,
    output reg  [7:0] ack_type,
    output reg  [1:0] ack_status,
    output reg  [7:0] ack_echo
);

    // The ACK is produced one clock later than the command pulses, so that
    // it reaches event_encoder on the same clock as the scan engine's
    // response (CURSOR, EMERGENCY(0)). Priority then orders them per §4:
    // EMERGENCY before ACK, ACK before CURSOR.
    reg       a_ev;
    reg [7:0] a_type;
    reg [1:0] a_status;
    reg [7:0] a_echo;

    always @(posedge clk) begin
        if (!rst_n) begin
            ack_ev     <= 1'b0;
            ack_type   <= 8'd0;
            ack_status <= 2'd0;
            ack_echo   <= 8'd0;
        end else begin
            ack_ev     <= a_ev;
            ack_type   <= a_type;
            ack_status <= a_status;
            ack_echo   <= a_echo;
        end
    end

    localparam [7:0] T_PING      = 8'h81,
                     T_SET_GROUP = 8'h82,
                     T_SET_PAGE  = 8'h83,
                     T_SET_SCAN  = 8'h84,
                     T_SET_PRESS = 8'h85,
                     T_PAUSE     = 8'h86,
                     T_EM_CLEAR  = 8'h87,
                     T_PREDICT   = 8'h88,
                     T_SET_MODE  = 8'h89,
                     T_SET_DWELL = 8'h8A;

    localparam [1:0] ST_OK = 2'd0, ST_VALUE = 2'd1, ST_STATE = 2'd2;

    assign chk_n = f_b2;
    assign chk_g = f_b3;

    reg [9:0] host_timer;

    // value checks
    wire [15:0] f_b12 = {f_b1, f_b2};
    wire scan_ok  = ((f_b12 == 16'd0) || ((f_b12 >= 16'd5) && (f_b12 <= 16'd300))) &&
                    (f_b3 >= 8'd1) && (f_b3 <= 8'd9);
    wire dwell_ok = (f_b12 >= 16'd5) && (f_b12 <= 16'd450);
    wire press_ok = (f_b1 >= 8'd1) && (f_b1 <= 8'd50) &&
                    (f_b2 >= 8'd3) && (f_b2 <= 8'd30) &&
                    ({1'b0, f_b3} >= {1'b0, f_b2} + 9'd5) && (f_b3 <= 8'd100);
    wire group_ok = (f_b1 <= 8'd15) && (f_b3 != 8'd0);

    always @(posedge clk) begin
        if (!rst_n) begin
            host_mode   <= 1'b0;
            paused      <= 1'b0;
            scan_period <= 9'd300;
            dwell       <= 9'd300;
            max_loops   <= 4'd3;
            accept_t    <= 6'd10;
            long_t      <= 5'd10;
            vlong_t     <= 7'd30;
            grp_we      <= 1'b0;
            grp_idx     <= 4'd0;
            grp_start   <= 8'd0;
            grp_len     <= 8'd0;
            pg_commit   <= 1'b0;
            pg_token    <= 8'd0;
            pg_n        <= 8'd0;
            pg_g        <= 5'd0;
            emerg_clear <= 1'b0;
            pq_ev       <= 1'b0;
            pq_addr     <= 6'd0;
            a_ev      <= 1'b0;
            a_type    <= 8'd0;
            a_status  <= 2'd0;
            a_echo    <= 8'd0;
            host_timer  <= 10'd0;
        end else begin
            grp_we      <= 1'b0;
            pg_commit   <= 1'b0;
            emerg_clear <= 1'b0;
            pq_ev       <= 1'b0;
            a_ev      <= 1'b0;

            // host-mode keepalive
            if (f_valid) begin
                host_timer <= 10'd0;
            end else if (host_mode && tick) begin
                if (host_timer == HOST_TIMEOUT_TICKS - 1) begin
                    host_timer <= 10'd0;
                    host_mode  <= 1'b0;
                    paused     <= 1'b0;
                end else begin
                    host_timer <= host_timer + 10'd1;
                end
            end

            if (f_valid) begin
                a_ev     <= 1'b1;
                a_type   <= f_type;
                a_echo   <= f_b1;
                a_status <= ST_OK;

                case (f_type)
                    T_PING: begin
                        // keepalive only
                    end

                    T_SET_GROUP: begin
                        if (group_ok) begin
                            grp_we    <= 1'b1;
                            grp_idx   <= f_b1[3:0];
                            grp_start <= f_b2;
                            grp_len   <= f_b3;
                        end else begin
                            a_status <= ST_VALUE;
                        end
                    end

                    T_SET_PAGE: begin
                        if (chk_ok) begin
                            pg_commit <= 1'b1;
                            pg_token  <= f_b1;
                            pg_n      <= f_b2;
                            pg_g      <= f_b3[4:0];
                            host_mode <= 1'b1;
                        end else begin
                            a_status <= ST_VALUE;
                        end
                    end

                    T_SET_SCAN: begin
                        if (scan_ok) begin
                            scan_period <= f_b12[8:0];
                            max_loops   <= f_b3[3:0];
                        end else begin
                            a_status <= ST_VALUE;
                        end
                    end

                    T_SET_PRESS: begin
                        if (press_ok) begin
                            accept_t <= f_b1[5:0];
                            long_t   <= f_b2[4:0];
                            vlong_t  <= f_b3[6:0];
                        end else begin
                            a_status <= ST_VALUE;
                        end
                    end

                    T_PAUSE: begin
                        if (f_b1 <= 8'd1) paused     <= f_b1[0];
                        else              a_status <= ST_VALUE;
                    end

                    T_EM_CLEAR: begin
                        emerg_clear <= 1'b1;
                    end

                    T_PREDICT: begin
                        if (PREDICTOR_EN == 0) begin
                            a_status <= ST_STATE;
                        end else if (f_b1 <= 8'd63) begin
                            pq_ev   <= 1'b1;
                            pq_addr <= f_b1[5:0];
                        end else begin
                            a_status <= ST_VALUE;
                        end
                    end

                    T_SET_MODE: begin
                        if (f_b1 == 8'd1) begin
                            host_mode <= 1'b1;
                        end else if (f_b1 == 8'd0) begin
                            host_mode <= 1'b0;
                            paused    <= 1'b0;
                        end else begin
                            a_status <= ST_VALUE;
                        end
                    end

                    T_SET_DWELL: begin
                        if (dwell_ok) dwell    <= f_b12[8:0];
                        else          a_status <= ST_VALUE;
                    end

                    default: begin
                        a_ev <= 1'b0;     // frame_rx never passes these
                    end
                endcase
            end
        end
    end

endmodule

`default_nettype wire
