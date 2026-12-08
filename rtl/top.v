`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// top : Nexys A7-100T top level, IntelliComm 2.0 (UART protocol v3)
//
//   Two modes (see docs/fpga-design.md):
//     standalone : the original comm_fsm + message_mem, driven by the onboard
//                  buttons exactly as in v1 (plus the optional legacy
//                  single-switch adapter, which only starts after the first
//                  press of the external switch). LEGACY_SPEAK is sent on
//                  each rising edge of msg_confirmed, LEGACY_STATE on change.
//     host       : the PC describes pages over UART; scan_engine scans them.
//                  Entered by SET_PAGE or SET_MODE(1); left after 5 s with no
//                  valid PC frame, or by SET_MODE(0).
//
//   Buttons (active high, debounced, act once on the press edge):
//     standalone: BTNU up, BTND down, BTNC select, BTNL back, BTNR emergency
//     host (§3.2, the user's main input):
//                 BTND next, BTNU previous (wrap, restart the step timer),
//                 BTNC = a switch short press, BTNL = a switch long press,
//                 BTNR = EMERGENCY. U/D/C/L are ignored in WAIT_PAGE/PAUSE.
//   JA1: external accessibility switch, active low (PULLUP in the XDC). It is
//   the only input of switch_input (BTNC is not ORed in since v3).
//   CPU_RESETN: active low.
//
//   LEDs (active high)
//     standalone (unchanged from v1):
//       [4:0] message ID, [6:5] category ID, [8:7] FSM state,
//       [9] message confirmed, [14:10] debounced {BTNR,BTNL,BTNC,BTNU,BTND},
//       [15] emergency
//     host:
//       [7:0] cursor index, [8] level (1 = item), [9] WAIT_PAGE,
//       [10] paused, [11] page valid, [12] JA1 switch down,
//       [13] toggles on every valid PC frame, [14] host mode (1),
//       [15] emergency latched
//
//   7-segment (segments and anodes active low)
//     standalone (unchanged): digit 3 = FSM state, digit 2 blank,
//                             digits 1..0 = message ID (00..23)
//     host: digit 3 = level (0 group / 1 item) with its decimal point lit,
//           digits 2..0 = cursor index (000..255), or "---" with no page
//-----------------------------------------------------------------------------
module top #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000,  // 10 ms at 100 MHz
    parameter integer SCAN_BITS       = 19,         // about 5.2 ms per frame
    parameter integer CLKS_PER_TICK   = 1_000_000,  // 10 ms protocol tick
    parameter integer CLKS_PER_BIT    = 868,        // 115200 baud
    parameter integer PREDICTOR_EN    = 1,
    parameter         MEM_FILE        = "pred_top3.mem",
    parameter integer LEGACY_ADAPTER  = 1
) (
    input  wire        CLK100MHZ,
    input  wire        CPU_RESETN,

    input  wire        BTNC,
    input  wire        BTNU,
    input  wire        BTNL,
    input  wire        BTNR,
    input  wire        BTND,

    input  wire        JA1,           // external switch, active low
    input  wire        UART_TXD_IN,   // PC -> FPGA
    output wire        UART_RXD_OUT,  // FPGA -> PC

    output wire [15:0] LED,

    output wire        CA, CB, CC, CD, CE, CF, CG,
    output wire        DP,
    output reg  [7:0]  AN,

    output wire [3:0]  VGA_R, VGA_G, VGA_B,
    output wire        VGA_HS, VGA_VS,

    output wire        AUD_PWM,       // mono audio jack, open drain
    output wire        AUD_SD         // audio amplifier enable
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

    // External switch: active low, inverted before the debouncer
    wire ja_clean;

    debouncer #(
        .DEBOUNCE_CYCLES (DEBOUNCE_CYCLES)
    ) u_debounce_ja1 (
        .clk       (CLK100MHZ),
        .rst_n     (rst_n),
        .noisy_btn (~JA1),
        .clean_btn (ja_clean)
    );

    //-------------------------------------------------------------------------
    // 10 ms tick
    //-------------------------------------------------------------------------
    wire tick;

    tick_gen #(
        .CLKS_PER_TICK (CLKS_PER_TICK)
    ) u_tick (
        .clk   (CLK100MHZ),
        .rst_n (rst_n),
        .tick  (tick)
    );

    //-------------------------------------------------------------------------
    // UART receive path: uart_rx -> frame_rx -> cmd_decoder
    //-------------------------------------------------------------------------
    wire [7:0] rx_data;
    wire       rx_valid, rx_ferr;

    uart_rx #(
        .CLKS_PER_BIT (CLKS_PER_BIT)
    ) u_uart_rx (
        .clk      (CLK100MHZ),
        .rst_n    (rst_n),
        .rxd      (UART_TXD_IN),
        .rx_data  (rx_data),
        .rx_valid (rx_valid),
        .rx_ferr  (rx_ferr)
    );

    wire       f_valid;
    wire [7:0] f_type, f_b1, f_b2, f_b3;

    frame_rx u_frame_rx (
        .clk      (CLK100MHZ),
        .rst_n    (rst_n),
        .rx_valid (rx_valid),
        .rx_data  (rx_data),
        .rx_ferr  (rx_ferr),
        .f_valid  (f_valid),
        .f_type   (f_type),
        .f_b1     (f_b1),
        .f_b2     (f_b2),
        .f_b3     (f_b3)
    );

    wire       host_mode, paused;
    wire [8:0] scan_period, dwell;
    wire [5:0] accept_t;
    wire [6:0] vlong_t;
    wire [3:0] max_loops;
    wire [4:0] long_t;
    wire       grp_we;
    wire [3:0] grp_idx;
    wire [7:0] grp_start, grp_len;
    wire [7:0] chk_n, chk_g;
    wire       chk_ok;
    wire       pg_commit;
    wire [7:0] pg_token, pg_n;
    wire [4:0] pg_g;
    wire       emerg_clear;
    wire       pq_ev;
    wire [5:0] pq_addr;
    wire       ack_ev;
    wire [7:0] ack_type, ack_echo;
    wire [1:0] ack_status;

    cmd_decoder #(
        .PREDICTOR_EN (PREDICTOR_EN)
    ) u_cmd (
        .clk         (CLK100MHZ),
        .rst_n       (rst_n),
        .tick        (tick),
        .f_valid     (f_valid),
        .f_type      (f_type),
        .f_b1        (f_b1),
        .f_b2        (f_b2),
        .f_b3        (f_b3),
        .host_mode   (host_mode),
        .paused      (paused),
        .scan_period (scan_period),
        .dwell       (dwell),
        .max_loops   (max_loops),
        .accept_t    (accept_t),
        .long_t      (long_t),
        .vlong_t     (vlong_t),
        .grp_we      (grp_we),
        .grp_idx     (grp_idx),
        .grp_start   (grp_start),
        .grp_len     (grp_len),
        .chk_n       (chk_n),
        .chk_g       (chk_g),
        .chk_ok      (chk_ok),
        .pg_commit   (pg_commit),
        .pg_token    (pg_token),
        .pg_n        (pg_n),
        .pg_g        (pg_g),
        .emerg_clear (emerg_clear),
        .pq_ev       (pq_ev),
        .pq_addr     (pq_addr),
        .ack_ev      (ack_ev),
        .ack_type    (ack_type),
        .ack_status  (ack_status),
        .ack_echo    (ack_echo)
    );

    //-------------------------------------------------------------------------
    // Switch: JA1 only (protocol v3 §3.2)
    //-------------------------------------------------------------------------
    wire sw_level = ja_clean;

    wire        sw_ev;
    wire [2:0]  sw_code;
    wire [15:0] sw_held;

    switch_input u_switch (
        .clk      (CLK100MHZ),
        .rst_n    (rst_n),
        .tick     (tick),
        .sw       (sw_level),
        .accept_t (accept_t),
        .long_t   (long_t),
        .vlong_t  (vlong_t),
        .ev_valid (sw_ev),
        .ev_code  (sw_code),
        .ev_held  (sw_held)
    );

    wire ev_down  = sw_ev && (sw_code == 3'd1);
    wire ev_short = sw_ev && (sw_code == 3'd2);
    wire ev_long  = sw_ev && (sw_code == 3'd3);
    wire ev_vlong = sw_ev && (sw_code == 3'd4);

    // Onboard button press edges (host mode, §3.2): one pulse per press
    reg  [4:0] btn_prev;

    always @(posedge CLK100MHZ) begin
        if (!rst_n) btn_prev <= 5'b0;
        else        btn_prev <= btn_clean;
    end

    wire [4:0] btn_rise  = btn_clean & ~btn_prev;
    wire       host_next = host_mode & btn_rise[0];   // BTND
    wire       host_prev = host_mode & btn_rise[1];   // BTNU
    wire       host_sel  = host_mode & btn_rise[2];   // BTNC
    wire       host_back = host_mode & btn_rise[3];   // BTNL
    wire       host_emer = host_mode & btn_rise[4];   // BTNR

    //-------------------------------------------------------------------------
    // Scan engine (host mode)
    //-------------------------------------------------------------------------
    wire       cursor_ev, cursor_level, select_ev, select_src;
    wire       back_ev, back_src, emerg_ev, emerg_raised, idle_ev;
    wire [7:0] cursor_idx, select_idx, token, cursor;
    wire [1:0] emerg_src;
    wire       page_valid, wait_page, level, emerg_latched;

    scan_engine u_scan (
        .clk           (CLK100MHZ),
        .rst_n         (rst_n),
        .tick          (tick),
        .enable        (host_mode),
        .scan_period   (scan_period),
        .dwell         (dwell),
        .max_loops     (max_loops),
        .paused        (paused),
        .sw_down       (sw_level),
        .ev_down       (ev_down),
        .ev_short      (ev_short),
        .ev_long       (ev_long),
        .ev_vlong      (ev_vlong),
        .btn_next      (host_next),
        .btn_prev      (host_prev),
        .btn_select    (host_sel),
        .btn_back      (host_back),
        .btn_emerg     (host_emer),
        .emerg_clear   (emerg_clear),
        .grp_we        (grp_we),
        .grp_idx       (grp_idx),
        .grp_start     (grp_start),
        .grp_len       (grp_len),
        .chk_n         (chk_n),
        .chk_g         (chk_g),
        .chk_ok        (chk_ok),
        .pg_commit     (pg_commit),
        .pg_token      (pg_token),
        .pg_n          (pg_n),
        .pg_g          (pg_g),
        .cursor_ev     (cursor_ev),
        .cursor_level  (cursor_level),
        .cursor_idx    (cursor_idx),
        .select_ev     (select_ev),
        .select_idx    (select_idx),
        .select_src    (select_src),
        .back_ev       (back_ev),
        .back_src      (back_src),
        .emerg_ev      (emerg_ev),
        .emerg_raised  (emerg_raised),
        .emerg_src     (emerg_src),
        .idle_ev       (idle_ev),
        .token         (token),
        .page_valid    (page_valid),
        .wait_page     (wait_page),
        .level         (level),
        .cursor        (cursor),
        .emerg_latched (emerg_latched)
    );

    //-------------------------------------------------------------------------
    // Optional legacy single-switch adapter (standalone mode)
    //   Inactive until the external switch is first pressed in standalone
    //   mode, so the button-only behaviour is exactly as in v1.
    //   Every scan_period a 'down' pulse; short = select, long = back,
    //   very long = emergency. The scan pauses while the switch is held.
    //   scan_period = 0 (auto-advance off) means no 'down' pulses.
    //-------------------------------------------------------------------------
    reg       leg_active;
    reg [12:0] leg_timer;
    reg       leg_down, leg_sel, leg_back, leg_emer;

    wire [12:0] leg_period = {1'b0, scan_period, 3'b000} + {3'b000, scan_period, 1'b0};

    always @(posedge CLK100MHZ) begin
        if (!rst_n || host_mode || LEGACY_ADAPTER == 0) begin
            leg_active <= 1'b0;
            leg_timer  <= 13'd0;
            leg_down   <= 1'b0;
            leg_sel    <= 1'b0;
            leg_back   <= 1'b0;
            leg_emer   <= 1'b0;
        end else begin
            leg_down <= 1'b0;
            leg_sel  <= ev_short;
            leg_back <= ev_long;
            leg_emer <= ev_vlong;
            if (ev_down) leg_active <= 1'b1;
            if (sw_ev) begin
                leg_timer <= 13'd0;
            end else if (leg_active && tick && !sw_level && scan_period != 9'd0) begin
                if (leg_timer + 13'd1 >= leg_period) begin
                    leg_timer <= 13'd0;
                    leg_down  <= 1'b1;
                end else begin
                    leg_timer <= leg_timer + 13'd1;
                end
            end
        end
    end

    //-------------------------------------------------------------------------
    // Menu FSM and message ROM (standalone mode)
    //-------------------------------------------------------------------------
    wire standalone = ~host_mode;

    wire [1:0] state;
    wire [1:0] cat_id;
    wire [4:0] msg_id;
    wire       msg_confirmed;
    wire       emergency_active;

    comm_fsm u_comm_fsm (
        .clk              (CLK100MHZ),
        .rst_n            (rst_n),
        .btn_up           (standalone & btn_clean[1]),
        .btn_down         (standalone & (btn_clean[0] | leg_down)),
        .btn_select       (standalone & (btn_clean[2] | leg_sel)),
        .btn_back         (standalone & (btn_clean[3] | leg_back)),
        .btn_emergency    (standalone & (btn_clean[4] | leg_emer)),
        .state            (state),
        .cat_id           (cat_id),
        .msg_id           (msg_id),
        .msg_confirmed    (msg_confirmed),
        .emergency_active (emergency_active)
    );

    // These outputs are not shown on the board yet (the PC shows the text
    // using LEGACY_SPEAK msg_id), so synthesis will trim them.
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
    // VGA monitor: standalone menu and message; a notice in host mode
    //-------------------------------------------------------------------------
    vga_text u_vga_text (
        .clk            (CLK100MHZ),
        .rst_n          (rst_n),
        .state          (state),
        .cat_id         (cat_id),
        .msg_id         (msg_id),
        .msg_confirmed  (msg_confirmed),
        .msg_text       (msg_text),
        .host_mode      (host_mode),
        .host_emergency (emerg_latched),
        .rgb            ({VGA_R, VGA_G, VGA_B}),
        .hsync          (VGA_HS),
        .vsync          (VGA_VS)
    );

    //-------------------------------------------------------------------------
    // Spoken menu on the mono audio jack (board button mode)
    //-------------------------------------------------------------------------
    wire voice_pwm;

    voice_player u_voice (
        .clk        (CLK100MHZ),
        .rst_n      (rst_n),
        .state      (state),
        .cat_id     (cat_id),
        .msg_id     (msg_id),
        .btn_select (btn_clean[2]),
        .btn_sos    (btn_clean[4]),
        .host_mode  (host_mode),
        .pwm        (voice_pwm),
        .playing    ()
    );

    assign AUD_PWM = voice_pwm ? 1'bz : 1'b0;
    assign AUD_SD  = 1'b1;

    // LEGACY_SPEAK on the rising edge of msg_confirmed; LEGACY_STATE on change
    reg       confirmed_prev;
    reg       sel_src;                 // 0 switch (adapter), 1 button
    reg [8:0] lstate_prev;
    reg       speak_ev, lstate_ev;

    wire [8:0] lstate_now = {state, cat_id, msg_id};

    always @(posedge CLK100MHZ) begin
        if (!rst_n) begin
            confirmed_prev <= 1'b0;
            sel_src        <= 1'b1;
            lstate_prev    <= 9'd0;
            speak_ev       <= 1'b0;
            lstate_ev      <= 1'b0;
        end else begin
            confirmed_prev <= msg_confirmed;
            lstate_prev    <= lstate_now;
            if (leg_sel)                         sel_src <= 1'b0;
            else if (standalone && btn_rise[2])  sel_src <= 1'b1;
            speak_ev  <= msg_confirmed & ~confirmed_prev;
            lstate_ev <= standalone & (lstate_now != lstate_prev);
        end
    end

    //-------------------------------------------------------------------------
    // Optional predictor ROM
    //-------------------------------------------------------------------------
    wire        pred_ev;
    wire [23:0] pred_data;

    generate
        if (PREDICTOR_EN != 0) begin : g_pred
            predictor_rom #(
                .MEM_FILE (MEM_FILE)
            ) u_pred (
                .clk   (CLK100MHZ),
                .rst_n (rst_n),
                .rd    (pq_ev),
                .addr  (pq_addr),
                .valid (pred_ev),
                .data  (pred_data)
            );
        end else begin : g_no_pred
            assign pred_ev   = 1'b0;
            assign pred_data = 24'hFFFFFF;
        end
    endgenerate

    //-------------------------------------------------------------------------
    // UART transmit path: event_encoder -> frame_tx -> uart_tx
    //-------------------------------------------------------------------------
    wire        emerg_flag = emerg_latched | (standalone & emergency_active);
    wire [4:0]  hb_flags   = {sw_level, wait_page, emerg_flag, paused, host_mode};

    wire        fr_valid, fr_ready;
    wire [31:0] fr_data;
    wire        enc_overflow;

    event_encoder u_enc (
        .clk          (CLK100MHZ),
        .rst_n        (rst_n),
        .tick         (tick),
        .token        (token),
        .cursor_ev    (cursor_ev),
        .cursor_level (cursor_level),
        .cursor_idx   (cursor_idx),
        .select_ev    (select_ev),
        .select_idx   (select_idx),
        .select_src   (select_src),
        .back_ev      (back_ev),
        .back_src     (back_src),
        .emerg_ev     (emerg_ev),
        .emerg_raised (emerg_raised),
        .emerg_src    (emerg_src),
        .idle_ev      (idle_ev),
        .ack_ev       (ack_ev),
        .ack_type     (ack_type),
        .ack_status   (ack_status),
        .ack_echo     (ack_echo),
        .sw_ev        (sw_ev),
        .sw_code      (sw_code),
        .sw_held      (sw_held),
        .speak_ev     (speak_ev),
        .speak_id     (msg_id),
        .speak_src    (sel_src),
        .lstate_ev    (lstate_ev),
        .lstate       (state),
        .lcat         (cat_id),
        .lmsg         (msg_id),
        .pred_ev      (pred_ev),
        .pred_data    (pred_data),
        .hb_flags     (hb_flags),
        .hb_period    (scan_period),
        .fr_valid     (fr_valid),
        .fr_data      (fr_data),
        .fr_ready     (fr_ready),
        .overflow     (enc_overflow)
    );

    wire       tx_start, tx_ready;
    wire [7:0] tx_data;

    frame_tx u_frame_tx (
        .clk      (CLK100MHZ),
        .rst_n    (rst_n),
        .fr_valid (fr_valid),
        .fr_data  (fr_data),
        .fr_ready (fr_ready),
        .tx_start (tx_start),
        .tx_data  (tx_data),
        .tx_ready (tx_ready)
    );

    uart_tx #(
        .CLKS_PER_BIT (CLKS_PER_BIT)
    ) u_uart_tx (
        .clk      (CLK100MHZ),
        .rst_n    (rst_n),
        .tx_start (tx_start),
        .tx_data  (tx_data),
        .tx_ready (tx_ready),
        .txd      (UART_RXD_OUT)
    );

    //-------------------------------------------------------------------------
    // LED outputs
    //-------------------------------------------------------------------------
    reg rx_toggle;

    always @(posedge CLK100MHZ) begin
        if (!rst_n)       rx_toggle <= 1'b0;
        else if (f_valid) rx_toggle <= ~rx_toggle;
    end

    wire [15:0] led_standalone = {emergency_active, btn_clean, msg_confirmed,
                                  state, cat_id, msg_id};
    wire [15:0] led_host       = {emerg_latched, host_mode, rx_toggle, sw_level,
                                  page_valid, paused, wait_page, level, cursor};

    assign LED = host_mode ? led_host : led_standalone;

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

    // Cursor index (0..255) to three decimal digits
    wire [7:0] cur_div10  = cursor / 8'd10;
    wire [3:0] cur_ones   = cursor % 8'd10;
    wire [3:0] cur_tens   = cur_div10 % 8'd10;
    wire [3:0] cur_hund   = cur_div10 / 8'd10;

    localparam [3:0] GLYPH_DASH  = 4'hE,
                     GLYPH_BLANK = 4'hF;

    reg [3:0] digit_value;
    reg       dp_on;

    always @* begin
        AN          = 8'hFF;       // all digits off
        digit_value = 4'd0;
        dp_on       = 1'b0;
        if (!host_mode) begin
            case (digit_sel)
                2'd0:    begin AN[0] = 1'b0; digit_value = id_ones[3:0];  end
                2'd1:    begin AN[1] = 1'b0; digit_value = id_tens;       end
                2'd3:    begin AN[3] = 1'b0; digit_value = {2'b00, state}; end
                default: begin /* digit 2 blank */                        end
            endcase
        end else begin
            case (digit_sel)
                2'd0:    begin AN[0] = 1'b0; digit_value = page_valid ? cur_ones : GLYPH_DASH; end
                2'd1:    begin AN[1] = 1'b0; digit_value = page_valid ? cur_tens : GLYPH_DASH; end
                2'd2:    begin AN[2] = 1'b0; digit_value = page_valid ? cur_hund : GLYPH_DASH; end
                default: begin AN[3] = 1'b0; digit_value = {3'b000, level}; dp_on = 1'b1; end
            endcase
        end
    end

    // Digit to segments, order {CA..CG}, 0 = segment lit
    reg [6:0] seg;

    always @* begin
        case (digit_value)
            4'd0:       seg = 7'b0000001;
            4'd1:       seg = 7'b1001111;
            4'd2:       seg = 7'b0010010;
            4'd3:       seg = 7'b0000110;
            4'd4:       seg = 7'b1001100;
            4'd5:       seg = 7'b0100100;
            4'd6:       seg = 7'b0100000;
            4'd7:       seg = 7'b0001111;
            4'd8:       seg = 7'b0000000;
            4'd9:       seg = 7'b0000100;
            GLYPH_DASH: seg = 7'b1111110;   // segment g only
            default:    seg = 7'b1111111;
        endcase
    end

    assign {CA, CB, CC, CD, CE, CF, CG} = seg;
    assign DP = ~dp_on;   // off in standalone mode

endmodule

`default_nettype wire
