`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// tb_top_host : full system test of top through its pins (protocol v3).
//   A PC model sends real protocol v2 frames into UART_TXD_IN and decodes
//   every frame on UART_RXD_OUT (start/stop bits, A5 header, checksum).
//   JA1 (active low) and the onboard buttons are driven as raw pins.
//
//   Small parameters: CLKS_PER_TICK = 200, CLKS_PER_BIT = 8,
//   DEBOUNCE_CYCLES = 4. One UART frame takes 480 clocks (2.4 ticks).
//-----------------------------------------------------------------------------
module tb_top_host;

    localparam integer CPT = 200;
    localparam integer CPB = 8;

    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg CPU_RESETN = 1'b0;
    reg BTNC = 1'b0, BTNU = 1'b0, BTNL = 1'b0, BTNR = 1'b0, BTND = 1'b0;
    reg JA1 = 1'b1;
    reg UART_TXD_IN = 1'b1;
    wire UART_RXD_OUT;
    wire [15:0] LED;
    wire CA, CB, CC, CD, CE, CF, CG, DP;
    wire [7:0] AN;

    top #(
        .DEBOUNCE_CYCLES (4),
        .SCAN_BITS       (4),
        .CLKS_PER_TICK   (CPT),
        .CLKS_PER_BIT    (CPB),
        .PREDICTOR_EN    (1),
        .MEM_FILE        ("../data/pred_test.mem"),
        .LEGACY_ADAPTER  (1)
    ) dut (
        .CLK100MHZ (clk), .CPU_RESETN (CPU_RESETN),
        .BTNC (BTNC), .BTNU (BTNU), .BTNL (BTNL), .BTNR (BTNR), .BTND (BTND),
        .JA1 (JA1), .UART_TXD_IN (UART_TXD_IN), .UART_RXD_OUT (UART_RXD_OUT),
        .LED (LED),
        .CA (CA), .CB (CB), .CC (CC), .CD (CD), .CE (CE), .CF (CF), .CG (CG),
        .DP (DP), .AN (AN)
    );

    integer tick_count = 0;
    always @(posedge clk) if (dut.tick) tick_count <= tick_count + 1;

    integer errors = 0;
    integer checks = 0;

    task check(input cond, input [511:0] label);
        begin
            checks = checks + 1;
            if (!cond) begin
                errors = errors + 1;
                $display("FAIL %0s (t=%0d ticks)", label, tick_count);
            end
        end
    endtask

    //-------------------------------------------------------------------------
    // PC transmitter: a single process sends queued frames (and keepalive
    // PINGs when auto_ping is set and the link has been quiet for 80 ticks)
    //-------------------------------------------------------------------------
    reg [7:0] q0 [0:255];
    reg [7:0] q1 [0:255];
    reg [7:0] q2 [0:255];
    reg [7:0] q3 [0:255];
    reg [7:0] q4 [0:255];
    reg [7:0] q5 [0:255];
    integer   q_wr = 0;
    integer   q_rd = 0;
    reg       auto_ping = 1'b0;
    integer   last_pc_tick = 0;
    integer   n_pings = 0;

    task pc_byte(input [7:0] b);
        integer i;
        begin
            UART_TXD_IN = 1'b0;
            repeat (CPB) @(negedge clk);
            for (i = 0; i < 8; i = i + 1) begin
                UART_TXD_IN = b[i];
                repeat (CPB) @(negedge clk);
            end
            UART_TXD_IN = 1'b1;
            repeat (CPB) @(negedge clk);
        end
    endtask

    always begin
        @(negedge clk);
        if (q_rd < q_wr) begin
            pc_byte(q0[q_rd % 256]); pc_byte(q1[q_rd % 256]); pc_byte(q2[q_rd % 256]);
            pc_byte(q3[q_rd % 256]); pc_byte(q4[q_rd % 256]); pc_byte(q5[q_rd % 256]);
            q_rd = q_rd + 1;
            last_pc_tick = tick_count;
        end else if (auto_ping && tick_count - last_pc_tick >= 80) begin
            pc_byte(8'hA5); pc_byte(8'h81); pc_byte(8'hEE);
            pc_byte(8'h00); pc_byte(8'h00); pc_byte(8'h81 ^ 8'hEE);
            last_pc_tick = tick_count;
            n_pings = n_pings + 1;
        end
    end

    // queue raw bytes and wait until they have been sent
    task pc_raw(input [7:0] b0, input [7:0] b1, input [7:0] b2,
                input [7:0] b3, input [7:0] b4, input [7:0] b5);
        integer my;
        begin
            my = q_wr;
            q0[my % 256] = b0; q1[my % 256] = b1; q2[my % 256] = b2;
            q3[my % 256] = b3; q4[my % 256] = b4; q5[my % 256] = b5;
            q_wr = q_wr + 1;
            while (q_rd <= my) @(negedge clk);
        end
    endtask

    task pc_frame(input [7:0] t, input [7:0] b1, input [7:0] b2, input [7:0] b3);
        begin
            pc_raw(8'hA5, t, b1, b2, b3, t ^ b1 ^ b2 ^ b3);
        end
    endtask

    //-------------------------------------------------------------------------
    // PC receiver: decodes UART_RXD_OUT into a frame log
    //-------------------------------------------------------------------------
    reg [7:0] f0 [0:4095];
    reg [7:0] f1 [0:4095];
    reg [7:0] f2 [0:4095];
    reg [7:0] f3 [0:4095];
    reg [7:0] f4 [0:4095];
    reg [7:0] f5 [0:4095];
    integer   ftime [0:4095];
    integer   n_fr = 0;
    integer   fmt_errors = 0;
    reg [7:0] buf_b [0:5];
    integer   n_buf = 0;
    reg       rx_enable = 1'b0;
    reg [7:0] rb;
    integer   bi;

    always begin
        @(negedge UART_RXD_OUT);
        if (rx_enable) begin
            repeat (CPB / 2) @(posedge clk);
            if (UART_RXD_OUT !== 1'b0) begin
                fmt_errors = fmt_errors + 1;
                $display("RX: false start at t=%0d", tick_count);
            end else begin
                for (bi = 0; bi < 8; bi = bi + 1) begin
                    repeat (CPB) @(posedge clk);
                    rb[bi] = UART_RXD_OUT;
                end
                repeat (CPB) @(posedge clk);
                if (UART_RXD_OUT !== 1'b1) begin
                    fmt_errors = fmt_errors + 1;
                    $display("RX: bad stop bit at t=%0d", tick_count);
                end
                if (n_buf == 0 && rb != 8'hA5) begin
                    fmt_errors = fmt_errors + 1;
                    $display("RX: byte %h where A5 expected", rb);
                end else begin
                    buf_b[n_buf] = rb;
                    n_buf = n_buf + 1;
                    if (n_buf == 6) begin
                        f0[n_fr] = buf_b[0]; f1[n_fr] = buf_b[1]; f2[n_fr] = buf_b[2];
                        f3[n_fr] = buf_b[3]; f4[n_fr] = buf_b[4]; f5[n_fr] = buf_b[5];
                        ftime[n_fr] = tick_count;
                        if ((buf_b[1] ^ buf_b[2] ^ buf_b[3] ^ buf_b[4]) != buf_b[5]) begin
                            fmt_errors = fmt_errors + 1;
                            $display("RX: bad checksum in frame %0d", n_fr);
                        end
                        n_fr = n_fr + 1;
                        n_buf = 0;
                    end
                end
            end
        end
    end

    //-------------------------------------------------------------------------
    // Frame expectations
    //   'Noise' frames are skipped unless the expected type is theirs:
    //   HEARTBEAT, keepalive PING ACKs (ACK 81 echo EE), and, when the skip
    //   flags are set, SWITCH and LEGACY_STATE.
    //-------------------------------------------------------------------------
    integer rd = 0;
    integer last_time = 0;
    reg     skip_sw  = 1'b1;
    reg     skip_lst = 1'b1;
    reg     skip_cur = 1'b0;

    function is_noise(input integer idx, input [7:0] exp_t);
        begin
            is_noise = 1'b0;
            if (f1[idx] == 8'h01 && exp_t != 8'h01) is_noise = 1'b1;
            if (f1[idx] == 8'h07 && f2[idx] == 8'h81 && f4[idx] == 8'hEE) is_noise = 1'b1;
            if (f1[idx] == 8'h06 && skip_sw  && exp_t != 8'h06) is_noise = 1'b1;
            if (f1[idx] == 8'h0B && skip_lst && exp_t != 8'h0B) is_noise = 1'b1;
            if (f1[idx] == 8'h02 && skip_cur && exp_t != 8'h02) is_noise = 1'b1;
        end
    endfunction

    // wait (up to max_ticks) for the next non-noise frame; returns its index
    // or -1
    task next_frame(input [7:0] exp_t, input integer max_ticks, output integer idx);
        integer t_end;
        begin
            idx = -1;
            t_end = tick_count + max_ticks;
            while (idx < 0 && tick_count < t_end) begin
                while (rd < n_fr && is_noise(rd, exp_t)) rd = rd + 1;
                if (rd < n_fr) begin
                    idx = rd;
                    rd  = rd + 1;
                end else begin
                    @(posedge clk);
                end
            end
        end
    endtask

    task expect_fr(input [7:0] t, input [7:0] b1, input [7:0] b2, input [7:0] b3,
                   input integer max_ticks, input [511:0] label);
        integer idx;
        begin
            next_frame(t, max_ticks, idx);
            checks = checks + 1;
            if (idx < 0) begin
                errors = errors + 1;
                $display("FAIL %0s: no frame (expected %h %h %h %h) t=%0d",
                         label, t, b1, b2, b3, tick_count);
            end else if (f0[idx] !== 8'hA5 || f1[idx] !== t || f2[idx] !== b1 ||
                         f3[idx] !== b2 || f4[idx] !== b3 ||
                         f5[idx] !== (t ^ b1 ^ b2 ^ b3)) begin
                errors = errors + 1;
                $display("FAIL %0s: got %h %h %h %h %h %h, expected A5 %h %h %h %h %h",
                         label, f0[idx], f1[idx], f2[idx], f3[idx], f4[idx], f5[idx],
                         t, b1, b2, b3, t ^ b1 ^ b2 ^ b3);
            end
            if (idx >= 0) last_time = ftime[idx];
        end
    endtask

    // exact six bytes, as written in the protocol document
    task expect_bytes(input [7:0] b0, input [7:0] b1, input [7:0] b2,
                      input [7:0] b3, input [7:0] b4, input [7:0] b5,
                      input integer max_ticks, input [511:0] label);
        integer idx;
        begin
            next_frame(b1, max_ticks, idx);
            checks = checks + 1;
            if (idx < 0) begin
                errors = errors + 1;
                $display("FAIL %0s: no frame", label);
            end else if (f0[idx] !== b0 || f1[idx] !== b1 || f2[idx] !== b2 ||
                         f3[idx] !== b3 || f4[idx] !== b4 || f5[idx] !== b5) begin
                errors = errors + 1;
                $display("FAIL %0s: got %h %h %h %h %h %h, expected %h %h %h %h %h %h",
                         label, f0[idx], f1[idx], f2[idx], f3[idx], f4[idx], f5[idx],
                         b0, b1, b2, b3, b4, b5);
            end
            if (idx >= 0) last_time = ftime[idx];
        end
    endtask

    // discard frames received so far
    task flush;
        begin
            rd = n_fr;
        end
    endtask

    // no non-noise frame for 'ticks'
    task expect_quiet(input integer ticks, input [511:0] label);
        integer idx;
        begin
            next_frame(8'h00, ticks, idx);
            checks = checks + 1;
            if (idx >= 0) begin
                errors = errors + 1;
                $display("FAIL %0s: unexpected frame %h %h %h %h", label,
                         f1[idx], f2[idx], f3[idx], f4[idx]);
            end
        end
    endtask

    // next HEARTBEAT that arrives from now on; check version (3), flags, period
    task expect_hb(input [7:0] flags, input [7:0] period, input [511:0] label);
        integer idx, t_end;
        begin
            idx = n_fr;
            t_end = tick_count + 150;
            while (tick_count < t_end && (idx >= n_fr || f1[idx] != 8'h01)) begin
                if (idx < n_fr) idx = idx + 1;
                else @(posedge clk);
            end
            checks = checks + 1;
            if (idx >= n_fr) begin
                errors = errors + 1;
                $display("FAIL %0s: no heartbeat", label);
            end else if (f2[idx] !== 8'd3 || f3[idx] !== flags || f4[idx] !== period) begin
                errors = errors + 1;
                $display("FAIL %0s: heartbeat %h %h %h, expected 03 %h %h",
                         label, f2[idx], f3[idx], f4[idx], flags, period);
            end
        end
    endtask

    //-------------------------------------------------------------------------
    // Pins
    //-------------------------------------------------------------------------
    task wait_ticks(input integer n);
        begin
            repeat (n) @(posedge dut.tick);
            @(negedge clk);
        end
    endtask

    task ja_press(input integer ticks);
        begin
            @(negedge clk) JA1 = 1'b0;
            wait_ticks(ticks);
            JA1 = 1'b1;
            repeat (20) @(negedge clk);
        end
    endtask

    task tap_btn(input integer which);   // 0 C, 1 L, 2 R, 3 U, 4 D
        begin
            @(negedge clk);
            case (which)
                0: BTNC = 1'b1;  1: BTNL = 1'b1;  2: BTNR = 1'b1;
                3: BTNU = 1'b1;  default: BTND = 1'b1;
            endcase
            repeat (20) @(negedge clk);
            BTNC = 1'b0; BTNL = 1'b0; BTNR = 1'b0; BTNU = 1'b0; BTND = 1'b0;
            repeat (20) @(negedge clk);
        end
    endtask

    integer t0, idx, sw_before, found_down, found_short;

    //-------------------------------------------------------------------------
    // Test sequence
    //-------------------------------------------------------------------------
    initial begin
        $dumpfile("tb_top_host.vcd");
        $dumpvars(1, tb_top_host);

        repeat (10) @(negedge clk);
        CPU_RESETN = 1'b1;
        repeat (10) @(negedge clk);
        rx_enable = 1'b1;
        check(UART_RXD_OUT === 1'b1, "UART line idles high");
        check(dut.host_mode === 1'b0, "starts in standalone mode");
        check(DP === 1'b1, "standalone: decimal point off");

        // 1. v3 reset defaults; heartbeat: version 3, flags 0, period 300
        //    saturated to 255
        check(dut.scan_period === 9'd300 && dut.dwell === 9'd300 && dut.max_loops === 4'd3,
              "reset defaults: period 300, dwell 300, loops 3");
        check(dut.accept_t === 6'd10 && dut.long_t === 5'd10 && dut.vlong_t === 7'd30,
              "reset defaults: accept 10, long 10, very long 30");
        expect_bytes(8'hA5, 8'h01, 8'h03, 8'h00, 8'hFF, 8'hFD, 150,
                     "standalone HEARTBEAT A5 01 03 00 FF FD");

        // 2. PING
        pc_frame(8'h81, 8'h5A, 8'h00, 8'h00);
        expect_bytes(8'hA5, 8'h07, 8'h81, 8'h00, 8'h5A, 8'hDC, 20, "PING -> ACK A5 07 81 00 5A DC");
        check(dut.host_mode === 1'b0, "PING does not enter host mode");

        // 3. bad checksum, unknown type, resync after garbage
        pc_raw(8'hA5, 8'h81, 8'h01, 8'h00, 8'h00, 8'h00);
        pc_raw(8'hA5, 8'h90, 8'h00, 8'h00, 8'h00, 8'h90);
        pc_raw(8'h00, 8'hA5, 8'h13, 8'hA5, 8'h81, 8'h11);  // junk, then a PING starts
        pc_raw(8'h00, 8'h00, 8'h90, 8'hFF, 8'hFF, 8'hFF);  // ... PING ends (A5 81 11 00 00 90)
        expect_fr(8'h07, 8'h81, 8'h00, 8'h11, 20, "resync on A5: PING 11 acknowledged");
        expect_quiet(10, "bad CHK / unknown TYPE / junk: no reply");

        // 4. worked example (protocol §6)
        pc_raw(8'hA5, 8'h82, 8'h00, 8'h00, 8'h04, 8'h86);
        expect_bytes(8'hA5, 8'h07, 8'h82, 8'h00, 8'h00, 8'h85, 20, "ACK SET_GROUP 0");
        pc_raw(8'hA5, 8'h82, 8'h01, 8'h04, 8'h06, 8'h81);
        expect_fr(8'h07, 8'h82, 8'h00, 8'h01, 20, "ACK SET_GROUP 1");
        pc_raw(8'hA5, 8'h82, 8'h02, 8'h0A, 8'h06, 8'h8C);
        expect_fr(8'h07, 8'h82, 8'h00, 8'h02, 20, "ACK SET_GROUP 2");
        pc_raw(8'hA5, 8'h82, 8'h03, 8'h10, 8'h04, 8'h95);
        expect_fr(8'h07, 8'h82, 8'h00, 8'h03, 20, "ACK SET_GROUP 3");
        auto_ping = 1'b1;
        pc_raw(8'hA5, 8'h83, 8'h07, 8'h14, 8'h04, 8'h94);
        expect_bytes(8'hA5, 8'h07, 8'h83, 8'h00, 8'h07, 8'h83, 20, "worked example: ACK ok");
        expect_bytes(8'hA5, 8'h02, 8'h07, 8'h00, 8'h00, 8'h05, 20, "worked example: CURSOR group 0");
        t0 = last_time;
        check(dut.host_mode === 1'b1, "SET_PAGE enters host mode");
        @(negedge clk);
        check(LED[14] === 1'b1 && LED[11] === 1'b1 && LED[8] === 1'b0 && LED[7:0] === 8'd0,
              "host LEDs: host, page valid, group level, cursor 0");
        check(DP === 1'b1 || DP === 1'b0, "DP driven");
        expect_hb(8'h01, 8'hFF, "host heartbeat flags = host_mode, period saturated");

        expect_fr(8'h02, 8'h07, 8'h00, 8'h01, 3100, "CURSOR group 1 after the default dwell");
        $display("info: delta %0d ticks", last_time - t0);
        check(last_time - t0 >= 2996 && last_time - t0 <= 3003,
              "default first dwell 30 s (3000 ticks, +-1 UART frame of queueing)");
        t0 = last_time;
        expect_fr(8'h02, 8'h07, 8'h00, 8'h02, 3100, "CURSOR group 2 after the default period");
        $display("info: delta %0d ticks", last_time - t0);
        check(last_time - t0 >= 2997 && last_time - t0 <= 3003,
              "default scan period 30 s (3000 ticks)");
        tap_btn(3);
        expect_fr(8'h02, 8'h07, 8'h00, 8'h01, 20, "BTNU back to group 1");

        // short press on group 1 -> ITEM level at item 4
        sw_before = n_fr;
        ja_press(30);
        expect_bytes(8'hA5, 8'h02, 8'h07, 8'h01, 8'h04, 8'h00, 20, "worked example: CURSOR item 4");
        // the SWITCH frames of that press (in any order relative to CURSOR)
        wait_ticks(10);
        found_down = 0; found_short = 0;
        for (idx = sw_before; idx < n_fr; idx = idx + 1) begin
            if (f1[idx] == 8'h06 && f2[idx] == 8'h01 && {f3[idx], f4[idx]} == 16'd0)
                found_down = 1;
            if (f1[idx] == 8'h06 && f2[idx] == 8'h02 &&
                {f3[idx], f4[idx]} >= 16'd29 && {f3[idx], f4[idx]} <= 16'd31)
                found_short = 1;
        end
        check(found_down == 1, "SWITCH down frame (held 0)");
        check(found_short == 1, "SWITCH short frame (held ~30 ticks)");

        ja_press(30);
        expect_bytes(8'hA5, 8'h03, 8'h07, 8'h04, 8'h00, 8'h00, 20, "worked example: SELECT item 4");
        t0 = last_time;
        @(negedge clk);
        check(dut.u_scan.wait_page === 1'b1 && LED[9] === 1'b1, "WAIT_PAGE after SELECT (LED9)");
        expect_hb(8'h09, 8'hFF, "heartbeat: host + wait_page");

        // presses that start in WAIT_PAGE are ignored; 3 s fallback
        ja_press(30);
        expect_fr(8'h02, 8'h07, 8'h00, 8'h00, 400, "3 s fallback: CURSOR group 0");
        $display("info: delta %0d ticks", last_time - t0);
        check(last_time - t0 >= 296 && last_time - t0 <= 303,
              "fallback after 300 ticks (+-1 UART frame)");

        // 7. board buttons (v3 §3.2). BTNC acts on the press edge, like a
        //    switch short press, and is NOT the switch: no SWITCH frames,
        //    LED12 / sw_level stay low while it is held
        sw_before = n_fr;
        @(negedge clk) BTNC = 1'b1;
        expect_fr(8'h02, 8'h07, 8'h01, 8'h00, 20, "BTNC press edge -> ITEM level item 0");
        wait_ticks(10);
        check(LED[12] === 1'b0 && dut.sw_level === 1'b0, "BTNC held: switch-down LED stays off");
        BTNC = 1'b0;
        repeat (20) @(negedge clk);
        tap_btn(4);
        expect_fr(8'h02, 8'h07, 8'h01, 8'h01, 20, "BTND -> item 1");
        tap_btn(3);
        expect_fr(8'h02, 8'h07, 8'h01, 8'h00, 20, "BTNU -> item 0");
        tap_btn(3);
        expect_fr(8'h02, 8'h07, 8'h01, 8'h03, 20, "BTNU wraps item 0 -> 3 (group 0 = items 0..3)");
        tap_btn(1);
        expect_fr(8'h02, 8'h07, 8'h00, 8'h00, 20, "BTNL in a group -> GROUP 0");
        tap_btn(3);
        expect_fr(8'h02, 8'h07, 8'h00, 8'h03, 20, "BTNU wraps group 0 -> 3");
        tap_btn(4);
        expect_fr(8'h02, 8'h07, 8'h00, 8'h00, 20, "BTND wraps group 3 -> 0");
        wait_ticks(5);
        found_down = 0;
        for (idx = sw_before; idx < n_fr; idx = idx + 1)
            if (f1[idx] == 8'h06) found_down = 1;
        check(found_down == 0, "board buttons produce no SWITCH frames");
        check(dut.u_comm_fsm.state === 2'd0, "comm_fsm untouched by buttons in host mode");

        // the external switch still works: short enters, long returns
        ja_press(30);
        expect_fr(8'h02, 8'h07, 8'h01, 8'h00, 20, "JA1 short -> ITEM level item 0");
        ja_press(120);
        expect_fr(8'h02, 8'h07, 8'h00, 8'h00, 20, "JA1 long at ITEM -> GROUP 0");

        // 8. BTNL at GROUP level -> BACK source 1; buttons ignored in WAIT_PAGE
        tap_btn(1);
        expect_bytes(8'hA5, 8'h04, 8'h07, 8'h01, 8'h00, 8'h02, 20, "BTNL -> BACK A5 04 07 01 00 02");
        tap_btn(4); tap_btn(3); tap_btn(0); tap_btn(1);
        expect_quiet(30, "BTND/BTNU/BTNC/BTNL ignored in WAIT_PAGE");

        // 9. SET_SCAN (16-bit period) and SET_DWELL
        pc_raw(8'hA5, 8'h84, 8'h01, 8'h2C, 8'h03, 8'hAA);
        expect_bytes(8'hA5, 8'h07, 8'h84, 8'h00, 8'h01, 8'h82, 20,
                     "protocol example SET_SCAN A5 84 01 2C 03 AA -> ACK ok");
        check(dut.scan_period === 9'd300 && dut.max_loops === 4'd3, "SET_SCAN 300/3 applied");
        pc_frame(8'h84, 8'h00, 8'h05, 8'h02);
        expect_fr(8'h07, 8'h84, 8'h00, 8'h00, 20, "SET_SCAN 5 (0.5 s) / loops 2 ok");
        pc_frame(8'h8A, 8'h00, 8'h0A, 8'h00);
        expect_fr(8'h07, 8'h8A, 8'h00, 8'h00, 20, "SET_DWELL 10 (1 s) ok");
        check(dut.scan_period === 9'd5 && dut.dwell === 9'd10 && dut.max_loops === 4'd2,
              "period 5, dwell 10, loops 2 applied");
        pc_frame(8'h83, 8'h08, 8'h03, 8'h00);
        expect_fr(8'h07, 8'h83, 8'h00, 8'h08, 20, "SET_PAGE token 8 flat ok");
        expect_fr(8'h02, 8'h08, 8'h01, 8'h00, 20, "token 8: CURSOR item 0");
        check(dut.u_scan.wait_page === 1'b0, "SET_PAGE leaves WAIT_PAGE");
        t0 = last_time;
        expect_fr(8'h02, 8'h08, 8'h01, 8'h01, 150, "token 8: item 1");
        $display("info: delta %0d ticks", last_time - t0);
        check(last_time - t0 >= 96 && last_time - t0 <= 103,
              "dwell 10 = 100 ticks (+-1 UART frame)");
        wait_ticks(20);
        tap_btn(4);
        expect_fr(8'h02, 8'h08, 8'h01, 8'h02, 20, "BTND -> item 2");
        t0 = last_time;
        expect_fr(8'h02, 8'h08, 8'h01, 8'h00, 100, "auto step after BTND wraps to item 0");
        $display("info: delta %0d ticks", last_time - t0);
        check(last_time - t0 >= 48 && last_time - t0 <= 53,
              "BTND restarted the step timer: full period (50 ticks) after the button");
        expect_hb(8'h01, 8'h05, "heartbeat period byte = 5");

        // 10. BTNR emergency, EMERGENCY_CLEAR
        flush;
        tap_btn(2);
        expect_bytes(8'hA5, 8'h05, 8'h01, 8'h01, 8'h00, 8'h05, 20, "BTNR -> EMERGENCY A5 05 01 01 00 05");
        @(negedge clk);
        check(LED[15] === 1'b1, "emergency LED latched");
        expect_hb(8'h0D, 8'h05, "heartbeat: host + emergency + wait_page");
        pc_frame(8'h87, 8'h00, 8'h00, 8'h00);
        expect_bytes(8'hA5, 8'h05, 8'h00, 8'h02, 8'h00, 8'h07, 20, "clear -> EMERGENCY A5 05 00 02 00 07");
        expect_bytes(8'hA5, 8'h07, 8'h87, 8'h00, 8'h00, 8'h80, 20, "ACK EMERGENCY_CLEAR");
        @(negedge clk);
        check(LED[15] === 1'b0, "emergency LED cleared");

        // 11. very long press fires while held
        flush;
        pc_frame(8'h83, 8'h09, 8'h03, 8'h00);
        expect_fr(8'h07, 8'h83, 8'h00, 8'h09, 20, "SET_PAGE token 9");
        expect_fr(8'h02, 8'h09, 8'h01, 8'h00, 20, "token 9 CURSOR");
        @(negedge clk) JA1 = 1'b0;
        wait_ticks(300);
        expect_bytes(8'hA5, 8'h05, 8'h01, 8'h00, 8'h00, 8'h04, 10, "very long -> EMERGENCY(1, switch)");
        check(JA1 === 1'b0, "EMERGENCY sent while the switch is still held");
        wait_ticks(50);
        JA1 = 1'b1;
        expect_quiet(20, "release after very long: nothing");
        pc_frame(8'h87, 8'h00, 8'h00, 8'h00);
        expect_fr(8'h05, 8'h00, 8'h02, 8'h00, 20, "clear");
        expect_fr(8'h07, 8'h87, 8'h00, 8'h00, 20, "ACK clear");

        // 12. value checks (page 9 is in WAIT_PAGE after the emergency)
        pc_frame(8'h84, 8'h00, 8'h04, 8'h02);
        expect_fr(8'h07, 8'h84, 8'h01, 8'h00, 20, "SET_SCAN period 4 -> status 1");
        pc_frame(8'h84, 8'h01, 8'h2D, 8'h02);
        expect_fr(8'h07, 8'h84, 8'h01, 8'h01, 20, "SET_SCAN period 301 -> status 1");
        pc_frame(8'h84, 8'hFF, 8'hFF, 8'h02);
        expect_fr(8'h07, 8'h84, 8'h01, 8'hFF, 20, "SET_SCAN period 65535 -> status 1");
        pc_frame(8'h84, 8'h00, 8'h05, 8'd0);
        expect_fr(8'h07, 8'h84, 8'h01, 8'h00, 20, "SET_SCAN loops 0 -> status 1");
        pc_frame(8'h84, 8'h00, 8'h05, 8'd10);
        expect_fr(8'h07, 8'h84, 8'h01, 8'h00, 20, "SET_SCAN loops 10 -> status 1");
        pc_frame(8'h8A, 8'h00, 8'h04, 8'h00);
        expect_fr(8'h07, 8'h8A, 8'h01, 8'h00, 20, "SET_DWELL 4 -> status 1");
        pc_frame(8'h8A, 8'h00, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h8A, 8'h01, 8'h00, 20, "SET_DWELL 0 -> status 1");
        pc_frame(8'h8A, 8'h01, 8'hC3, 8'h00);
        expect_fr(8'h07, 8'h8A, 8'h01, 8'h01, 20, "SET_DWELL 451 -> status 1");
        check(dut.scan_period === 9'd5 && dut.dwell === 9'd10 && dut.max_loops === 4'd2,
              "rejected SET_SCAN/SET_DWELL change nothing");
        pc_frame(8'h8A, 8'h01, 8'hC2, 8'h00);
        expect_fr(8'h07, 8'h8A, 8'h00, 8'h01, 20, "SET_DWELL 450 (max) ok");
        check(dut.dwell === 9'd450, "dwell 450 applied");
        pc_frame(8'h8A, 8'h00, 8'h0A, 8'h00);
        expect_fr(8'h07, 8'h8A, 8'h00, 8'h00, 20, "SET_DWELL back to 10");
        pc_frame(8'h85, 8'd10, 8'd10, 8'd14);
        expect_fr(8'h07, 8'h85, 8'h01, 8'd10, 20, "SET_PRESS vlong < long+5 -> status 1");
        pc_frame(8'h85, 8'd0, 8'd10, 8'd30);
        expect_fr(8'h07, 8'h85, 8'h01, 8'd0, 20, "SET_PRESS accept 0 -> status 1");
        pc_frame(8'h85, 8'd10, 8'd10, 8'd15);
        expect_fr(8'h07, 8'h85, 8'h00, 8'd10, 20, "SET_PRESS 10/10/15 ok");
        check(dut.vlong_t === 7'd15, "SET_PRESS applied");
        pc_frame(8'h85, 8'd10, 8'd10, 8'd30);
        expect_fr(8'h07, 8'h85, 8'h00, 8'd10, 20, "SET_PRESS back to defaults");
        pc_frame(8'h82, 8'd16, 8'h00, 8'h01);
        expect_fr(8'h07, 8'h82, 8'h01, 8'd16, 20, "SET_GROUP index 16 -> status 1");
        pc_frame(8'h82, 8'd0, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h82, 8'h01, 8'd0, 20, "SET_GROUP len 0 -> status 1");

        // 13. invalid SET_PAGE keeps the old page
        pc_frame(8'h83, 8'h0A, 8'h05, 8'h02);
        expect_fr(8'h07, 8'h83, 8'h01, 8'h0A, 20, "SET_PAGE with undefined groups -> status 1");
        pc_frame(8'h83, 8'h0A, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h83, 8'h01, 8'h0A, 20, "SET_PAGE N=0 -> status 1");
        check(dut.u_scan.token === 8'h09, "old page (token 9) kept");
        expect_fr(8'h02, 8'h09, 8'h01, 8'h00, 400, "old page keeps scanning after fallback");

        // 14. PAUSE
        pc_frame(8'h86, 8'h01, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h86, 8'h00, 8'h01, 20, "PAUSE 1 ok");
        ja_press(20);
        tap_btn(4); tap_btn(3); tap_btn(0); tap_btn(1);
        expect_quiet(120, "paused: no CURSOR; switch and BTND/BTNU/BTNC/BTNL ignored");
        expect_hb(8'h03, 8'h05, "heartbeat: host + paused");
        tap_btn(2);
        expect_fr(8'h05, 8'h01, 8'h01, 8'h00, 20, "paused: BTNR still raises EMERGENCY");
        pc_frame(8'h87, 8'h00, 8'h00, 8'h00);
        expect_fr(8'h05, 8'h00, 8'h02, 8'h00, 20, "clear");
        expect_fr(8'h07, 8'h87, 8'h00, 8'h00, 20, "ACK clear");
        pc_frame(8'h86, 8'h02, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h86, 8'h01, 8'h02, 20, "PAUSE 2 -> status 1");
        pc_frame(8'h86, 8'h00, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h86, 8'h00, 8'h00, 20, "PAUSE 0 ok");
        next_frame(8'h02, 400, idx);
        check(idx >= 0 && f1[idx] == 8'h02 && f2[idx] == 8'h09, "scanning resumes after PAUSE 0");

        // 15. predictor
        pc_frame(8'h88, 8'h05, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h88, 8'h00, 8'h05, 20, "PREDICT_QUERY 5 ok");
        expect_fr(8'h09, 8'h06, 8'h0F, 8'h0A, 20, "PREDICT_RESULT entry 5 = 06 0F 0A");
        pc_frame(8'h88, 8'h08, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h88, 8'h00, 8'h08, 20, "PREDICT_QUERY 8 ok");
        expect_fr(8'h09, 8'h09, 8'h18, 8'hFF, 20, "PREDICT_RESULT entry 8 = 09 18 FF");
        pc_frame(8'h88, 8'd64, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h88, 8'h01, 8'd64, 20, "PREDICT_QUERY 64 -> status 1");
        expect_quiet(10, "no PREDICT_RESULT for a bad index");

        // 15b. scan period 0 = auto-advance off: no CURSOR steps, no IDLE;
        //      the buttons still move the cursor
        pc_frame(8'h84, 8'h00, 8'h00, 8'h01);
        expect_fr(8'h07, 8'h84, 8'h00, 8'h00, 20, "SET_SCAN period 0 (off) loops 1 ok");
        pc_frame(8'h83, 8'h0C, 8'h03, 8'h00);
        expect_fr(8'h07, 8'h83, 8'h00, 8'h0C, 20, "SET_PAGE token 12");
        expect_fr(8'h02, 8'h0C, 8'h01, 8'h00, 20, "token 12 CURSOR item 0");
        expect_hb(8'h01, 8'h00, "heartbeat period byte 0 = auto-advance off");
        expect_quiet(400, "period 0: no auto-advance and no IDLE (loops 1)");
        tap_btn(4);
        expect_fr(8'h02, 8'h0C, 8'h01, 8'h01, 20, "period 0: BTND moves the cursor");
        expect_quiet(300, "period 0: still no auto-advance");
        pc_frame(8'h84, 8'h00, 8'h05, 8'h02);
        expect_fr(8'h07, 8'h84, 8'h00, 8'h00, 20, "SET_SCAN back to 5 / 2");

        // 16. SET_MODE (page 12 is scanning: ignore its CURSOR frames here)
        skip_cur = 1'b1;
        pc_frame(8'h89, 8'h02, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h89, 8'h01, 8'h02, 20, "SET_MODE 2 -> status 1");
        pc_frame(8'h89, 8'h00, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h89, 8'h00, 8'h00, 20, "SET_MODE 0 ok");
        skip_cur = 1'b0;
        @(negedge clk);
        check(dut.host_mode === 1'b0 && dut.u_scan.page_valid === 1'b0,
              "SET_MODE 0: standalone, page dropped");
        expect_hb(8'h00, 8'h05, "heartbeat: standalone");
        pc_frame(8'h89, 8'h01, 8'h00, 8'h00);
        expect_fr(8'h07, 8'h89, 8'h00, 8'h01, 20, "SET_MODE 1 ok");
        @(negedge clk);
        check(dut.host_mode === 1'b1 && LED[14] === 1'b1 && LED[11] === 1'b0,
              "SET_MODE 1: host mode without a page");
        ja_press(20);
        expect_quiet(20, "no page: short press does nothing");

        // 17. host-mode timeout
        auto_ping = 1'b0;
        wait_ticks(5);
        t0 = last_pc_tick;
        while (tick_count < t0 + 495) @(negedge clk);
        check(dut.host_mode === 1'b1, "still host mode just before 5 s");
        while (tick_count < t0 + 505) @(negedge clk);
        check(dut.host_mode === 1'b0, "standalone after 5 s with no PC frame");
        expect_hb(8'h00, 8'h05, "heartbeat after timeout: standalone");

        // 18. standalone: buttons drive comm_fsm, LEGACY_STATE / LEGACY_SPEAK
        skip_lst = 1'b0;
        skip_sw  = 1'b0;
        rd = n_fr;
        tap_btn(0);
        expect_bytes(8'hA5, 8'h0B, 8'h01, 8'h00, 8'h00, 8'h0A, 20, "LEGACY_STATE cat menu");
        @(negedge clk);
        check(LED === {1'b0, 5'b00000, 1'b0, 2'd1, 2'd0, 5'd0}, "standalone LED map (v1)");
        check(DP === 1'b1, "standalone: decimal point off");
        tap_btn(4);
        expect_bytes(8'hA5, 8'h0B, 8'h01, 8'h00, 8'h01, 8'h0B, 20, "LEGACY_STATE msg 1");
        tap_btn(0);
        expect_bytes(8'hA5, 8'h0B, 8'h02, 8'h00, 8'h01, 8'h08, 20, "LEGACY_STATE msg view");
        tap_btn(0);
        expect_bytes(8'hA5, 8'h08, 8'h01, 8'h01, 8'h00, 8'h08, 20, "LEGACY_SPEAK msg 1 source button");
        expect_quiet(20, "buttons in standalone: no SWITCH frames");

        // 19. legacy single-switch adapter
        tap_btn(1);                                     // back to cat menu
        expect_fr(8'h0B, 8'h01, 8'h00, 8'h01, 20, "BTNL back to cat menu");
        ja_press(20);                                   // short: select
        expect_fr(8'h06, 8'h01, 8'h00, 8'h00, 20, "SWITCH down (JA1, standalone)");
        next_frame(8'h06, 20, idx);
        check(idx >= 0 && f1[idx] == 8'h06 && f2[idx] == 8'h02, "SWITCH short (JA1, standalone)");
        expect_fr(8'h0B, 8'h02, 8'h00, 8'h01, 20, "adapter: short = select -> msg view");
        ja_press(20);                                   // short: confirm
        expect_fr(8'h06, 8'h01, 8'h00, 8'h00, 20, "SWITCH down 2");
        next_frame(8'h06, 20, idx);
        expect_fr(8'h08, 8'h01, 8'h00, 8'h00, 20, "adapter: LEGACY_SPEAK msg 1 source switch");
        skip_sw = 1'b1;
        ja_press(110);                                  // long: back
        expect_fr(8'h0B, 8'h01, 8'h00, 8'h01, 20, "adapter: long = back -> cat menu");
        expect_fr(8'h0B, 8'h01, 8'h00, 8'h02, 80, "adapter: scan tick = down");
        @(negedge clk) JA1 = 1'b0;
        wait_ticks(305);
        JA1 = 1'b1;
        expect_fr(8'h0B, 8'h03, 8'h03, 8'd18, 20, "adapter: very long = emergency");
        @(negedge clk);
        check(LED[15] === 1'b1, "standalone emergency LED");
        expect_hb(8'h04, 8'h05, "standalone heartbeat: emergency flag");

        // 20. back to host mode: adapter stops, comm_fsm frozen
        skip_lst = 1'b1;
        pc_frame(8'h83, 8'h0B, 8'h02, 8'h00);
        expect_fr(8'h07, 8'h83, 8'h00, 8'h0B, 20, "SET_PAGE token 11 re-enters host mode");
        expect_fr(8'h02, 8'h0B, 8'h01, 8'h00, 20, "token 11 CURSOR");
        sw_before = dut.u_comm_fsm.msg_id;
        wait_ticks(80);
        check(dut.u_comm_fsm.msg_id === sw_before, "comm_fsm frozen in host mode");

        // final
        check(fmt_errors == 0, "every FPGA frame well formed (A5, CHK, stop bits)");
        check(dut.enc_overflow === 1'b0, "no event FIFO overflow");
        $display("info: %0d frames received, %0d keepalive pings sent", n_fr, n_pings);

        if (errors == 0) $display("TEST PASSED (%0d checks)", checks);
        else             $display("TEST FAILED (%0d errors in %0d checks)", errors, checks);
        $finish;
    end

    initial begin
        #200_000_000;
        $display("TEST FAILED (timeout)");
        $finish;
    end

endmodule

`default_nettype wire
