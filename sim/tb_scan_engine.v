`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// tb_scan_engine : self-checking testbench for switch_input + scan_engine.
//   A free-running tick every 4 clocks; tick_count gives event times in ticks.
//   Events are logged as protocol-like records {type, b1, b2, b3, time}:
//     2 CURSOR(token, level, idx)  3 SELECT(token, idx, src)
//     4 BACK(token, src, 0)        5 EMERGENCY(raised, src, 0)
//     10 IDLE(token, 0, 0)
//-----------------------------------------------------------------------------
module tb_scan_engine;

    reg clk = 1'b0;
    reg rst_n = 1'b0;
    always #5 clk = ~clk;

    // tick every 4 clocks
    reg [1:0] tdiv = 2'd0;
    reg       tick = 1'b0;
    integer   tick_count = 0;
    always @(posedge clk) begin
        tdiv <= tdiv + 2'd1;
        tick <= (tdiv == 2'd3);
        if (tick) tick_count <= tick_count + 1;
    end

    // configuration
    reg        enable      = 1'b1;
    reg [8:0]  scan_period = 9'd3;     // 30 ticks (engine itself does no range check)
    reg [8:0]  dwell       = 9'd5;     // 50 ticks
    reg [3:0]  max_loops   = 4'd2;
    reg        paused      = 1'b0;
    reg [5:0]  accept_t    = 6'd1;     // 1 tick
    reg [4:0]  long_t      = 5'd3;     // 30 ticks
    reg [6:0]  vlong_t     = 7'd8;     // 80 ticks

    reg        sw = 1'b0;
    reg        btn_back = 1'b0, btn_emerg = 1'b0, emerg_clear = 1'b0;
    reg        btn_next = 1'b0, btn_prev = 1'b0, btn_select = 1'b0;
    reg        grp_we = 1'b0;
    reg [3:0]  grp_idx = 4'd0;
    reg [7:0]  grp_start = 8'd0, grp_len = 8'd0;
    reg [7:0]  chk_n = 8'd0, chk_g = 8'd0;
    reg        pg_commit = 1'b0;
    reg [7:0]  pg_token = 8'd0, pg_n = 8'd0;
    reg [4:0]  pg_g = 5'd0;

    wire        ev_valid;
    wire [2:0]  ev_code;
    wire [15:0] ev_held;

    switch_input u_sw (
        .clk (clk), .rst_n (rst_n), .tick (tick), .sw (sw),
        .accept_t (accept_t), .long_t (long_t), .vlong_t (vlong_t),
        .ev_valid (ev_valid), .ev_code (ev_code), .ev_held (ev_held)
    );

    wire chk_ok;
    wire cursor_ev, cursor_level, select_ev, select_src, back_ev, back_src;
    wire emerg_ev, emerg_raised, idle_ev;
    wire [7:0] cursor_idx, select_idx, token, cursor;
    wire [1:0] emerg_src;
    wire page_valid, wait_page, level, emerg_latched;

    scan_engine dut (
        .clk (clk), .rst_n (rst_n), .tick (tick), .enable (enable),
        .scan_period (scan_period), .dwell (dwell), .max_loops (max_loops),
        .paused (paused), .sw_down (sw),
        .ev_down  (ev_valid && ev_code == 3'd1),
        .ev_short (ev_valid && ev_code == 3'd2),
        .ev_long  (ev_valid && ev_code == 3'd3),
        .ev_vlong (ev_valid && ev_code == 3'd4),
        .btn_next (btn_next), .btn_prev (btn_prev), .btn_select (btn_select),
        .btn_back (btn_back), .btn_emerg (btn_emerg), .emerg_clear (emerg_clear),
        .grp_we (grp_we), .grp_idx (grp_idx), .grp_start (grp_start), .grp_len (grp_len),
        .chk_n (chk_n), .chk_g (chk_g), .chk_ok (chk_ok),
        .pg_commit (pg_commit), .pg_token (pg_token), .pg_n (pg_n), .pg_g (pg_g),
        .cursor_ev (cursor_ev), .cursor_level (cursor_level), .cursor_idx (cursor_idx),
        .select_ev (select_ev), .select_idx (select_idx), .select_src (select_src),
        .back_ev (back_ev), .back_src (back_src),
        .emerg_ev (emerg_ev), .emerg_raised (emerg_raised), .emerg_src (emerg_src),
        .idle_ev (idle_ev),
        .token (token), .page_valid (page_valid), .wait_page (wait_page),
        .level (level), .cursor (cursor), .emerg_latched (emerg_latched)
    );

    //-------------------------------------------------------------------------
    // Event log
    //-------------------------------------------------------------------------
    reg [7:0] lt [0:1023];
    reg [7:0] l1 [0:1023];
    reg [7:0] l2 [0:1023];
    reg [7:0] l3 [0:1023];
    integer   ltime [0:1023];
    integer   n_ev = 0;
    integer   rd = 0;
    integer   k;

    always @(posedge clk) begin
        k = n_ev;
        if (emerg_ev) begin
            lt[k] = 8'd5; l1[k] = {7'd0, emerg_raised}; l2[k] = {6'd0, emerg_src};
            l3[k] = 8'd0; ltime[k] = tick_count; k = k + 1;
        end
        if (select_ev) begin
            lt[k] = 8'd3; l1[k] = token; l2[k] = select_idx; l3[k] = {7'd0, select_src};
            ltime[k] = tick_count; k = k + 1;
        end
        if (back_ev) begin
            lt[k] = 8'd4; l1[k] = token; l2[k] = {7'd0, back_src}; l3[k] = 8'd0;
            ltime[k] = tick_count; k = k + 1;
        end
        if (cursor_ev) begin
            lt[k] = 8'd2; l1[k] = token; l2[k] = {7'd0, cursor_level}; l3[k] = cursor_idx;
            ltime[k] = tick_count; k = k + 1;
        end
        if (idle_ev) begin
            lt[k] = 8'd10; l1[k] = token; l2[k] = 8'd0; l3[k] = 8'd0;
            ltime[k] = tick_count; k = k + 1;
        end
        n_ev = k;
    end

    integer errors = 0;
    integer checks = 0;
    integer last_time = 0;

    task check(input cond, input [511:0] label);
        begin
            checks = checks + 1;
            if (!cond) begin
                errors = errors + 1;
                $display("FAIL %0s (t=%0d ticks)", label, tick_count);
            end
        end
    endtask

    // wait up to max_ticks for the next event and compare it
    task expect_ev(input [7:0] t, input [7:0] b1, input [7:0] b2, input [7:0] b3,
                   input [511:0] label);
        integer w;
        begin
            w = 0;
            while (rd >= n_ev && w < 2000) begin
                @(posedge clk); w = w + 1;
            end
            #1;
            checks = checks + 1;
            if (rd >= n_ev) begin
                errors = errors + 1;
                $display("FAIL %0s: no event (expected %0d %0d %0d %0d)", label, t, b1, b2, b3);
            end else begin
                if (lt[rd] !== t || l1[rd] !== b1 || l2[rd] !== b2 || l3[rd] !== b3) begin
                    errors = errors + 1;
                    $display("FAIL %0s: got %0d %0d %0d %0d, expected %0d %0d %0d %0d",
                             label, lt[rd], l1[rd], l2[rd], l3[rd], t, b1, b2, b3);
                end
                last_time = ltime[rd];
                rd = rd + 1;
            end
        end
    endtask

    // same, plus check the delay in ticks since the previous expected event
    task expect_ev_dt(input [7:0] t, input [7:0] b1, input [7:0] b2, input [7:0] b3,
                      input integer dt, input [511:0] label);
        integer prev;
        begin
            prev = last_time;
            expect_ev(t, b1, b2, b3, label);
            checks = checks + 1;
            if (last_time - prev != dt) begin
                errors = errors + 1;
                $display("FAIL %0s: delay %0d ticks, expected %0d", label, last_time - prev, dt);
            end
        end
    endtask

    task expect_quiet(input integer ticks, input [511:0] label);
        begin
            repeat (ticks) @(posedge tick);
            @(posedge clk); #1;
            checks = checks + 1;
            if (rd != n_ev) begin
                errors = errors + 1;
                $display("FAIL %0s: unexpected event %0d %0d %0d %0d", label,
                         lt[rd], l1[rd], l2[rd], l3[rd]);
                rd = n_ev;
            end
        end
    endtask

    task wait_ticks(input integer n);
        begin
            repeat (n) @(posedge tick);
            @(negedge clk);
        end
    endtask

    task set_group(input [3:0] idx, input [7:0] start, input [7:0] len);
        begin
            @(negedge clk);
            grp_idx = idx; grp_start = start; grp_len = len; grp_we = 1'b1;
            @(negedge clk) grp_we = 1'b0;
        end
    endtask

    // validate, and commit when valid; checks chk_ok against exp_ok
    task set_page(input [7:0] tok, input [7:0] n, input [7:0] g, input exp_ok,
                  input [511:0] label);
        begin
            @(negedge clk);
            chk_n = n; chk_g = g;
            #1;
            check(chk_ok === exp_ok, label);
            if (chk_ok) begin
                pg_token = tok; pg_n = n; pg_g = g[4:0]; pg_commit = 1'b1;
                @(negedge clk) pg_commit = 1'b0;
            end
        end
    endtask

    // hold the switch for k ticks
    task press(input integer k);
        begin
            @(negedge clk) sw = 1'b1;
            repeat (k) @(posedge tick);
            @(negedge clk);
            @(negedge clk) sw = 1'b0;
            @(negedge clk);
            @(negedge clk);
        end
    endtask

    task pulse_next;  begin @(negedge clk) btn_next = 1'b1;  @(negedge clk) btn_next = 1'b0;  end endtask
    task pulse_prev;  begin @(negedge clk) btn_prev = 1'b1;  @(negedge clk) btn_prev = 1'b0;  end endtask
    task pulse_sel;   begin @(negedge clk) btn_select = 1'b1; @(negedge clk) btn_select = 1'b0; end endtask
    task pulse_back;  begin @(negedge clk) btn_back = 1'b1;  @(negedge clk) btn_back = 1'b0;  end endtask
    task pulse_emerg; begin @(negedge clk) btn_emerg = 1'b1; @(negedge clk) btn_emerg = 1'b0; end endtask
    task pulse_clear; begin @(negedge clk) emerg_clear = 1'b1; @(negedge clk) emerg_clear = 1'b0; end endtask

    integer j, n_idle;

    initial begin
        $dumpfile("tb_scan_engine.vcd");
        $dumpvars(0, tb_scan_engine);

        repeat (5) @(negedge clk);
        rst_n = 1'b1;
        repeat (5) @(negedge clk);

        //---------------------------------------------------------------------
        // No page: nothing happens, presses ignored
        //---------------------------------------------------------------------
        press(5);
        expect_quiet(100, "no page: no events");
        check(page_valid === 1'b0, "no page after reset");

        //---------------------------------------------------------------------
        // Invalid pages
        //---------------------------------------------------------------------
        set_page(8'd1, 8'd0, 8'd0, 1'b0, "N=0 rejected");
        set_page(8'd1, 8'd5, 8'd17, 1'b0, "G=17 rejected");
        set_page(8'd1, 8'd5, 8'd2, 1'b0, "G=2 with no staged groups rejected");
        set_group(4'd0, 8'd0, 8'd3);
        set_group(4'd1, 8'd3, 8'd3);
        set_page(8'd1, 8'd5, 8'd2, 1'b0, "start+len > N rejected");
        check(page_valid === 1'b0, "still no page");

        //---------------------------------------------------------------------
        // Flat page: token 1, N=3, G=0. First dwell 50, period 30, wrap
        //---------------------------------------------------------------------
        set_page(8'd1, 8'd3, 8'd0, 1'b1, "flat page valid");
        expect_ev(8'd2, 8'd1, 8'd1, 8'd0, "flat: CURSOR item 0 on commit");
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd1, 50, "flat: item 1 after first dwell");
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd2, 30, "flat: item 2 after period");
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd0, 30, "flat: wrap to item 0");
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd1, 50, "flat: dwell again on item 0");
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd2, 30, "flat: item 2");
        // that was 6 steps = 2 passes with max_loops 2 -> IDLE once
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd0, 30, "flat: wrap (2nd pass done)");
        expect_ev(8'd10, 8'd1, 8'd0, 8'd0, "flat: IDLE after max_loops");
        // the next 2 passes: no second IDLE
        for (j = 0; j < 6; j = j + 1)
            expect_ev(8'd2, 8'd1, 8'd1, (j + 1) % 3, "flat: keeps scanning, no 2nd IDLE");

        //---------------------------------------------------------------------
        // Flat page: short press selects the item; WAIT_PAGE; fallback 3 s
        //---------------------------------------------------------------------
        press(5);
        expect_ev(8'd3, 8'd1, 8'd0, 8'd0, "flat: SELECT item 0");
        check(wait_page === 1'b1, "WAIT_PAGE after SELECT");
        // press starting in WAIT_PAGE is ignored
        wait_ticks(20);
        press(5);
        press(40);
        expect_quiet(150, "presses in WAIT_PAGE ignored");
        expect_ev_dt(8'd2, 8'd1, 8'd1, 8'd0, 300, "flat: 3 s fallback resumes at level start");
        check(wait_page === 1'b0, "left WAIT_PAGE after fallback");

        // long press on a flat page -> BACK
        press(35);
        expect_ev(8'd4, 8'd1, 8'd0, 8'd0, "flat: long press -> BACK");
        check(wait_page === 1'b1, "WAIT_PAGE after BACK");

        //---------------------------------------------------------------------
        // Grouped page: token 2, N=10, groups (0,4) (4,1) (5,5)
        //---------------------------------------------------------------------
        set_group(4'd0, 8'd0, 8'd4);
        set_group(4'd1, 8'd4, 8'd1);
        set_group(4'd2, 8'd5, 8'd5);
        set_page(8'd2, 8'd10, 8'd3, 1'b1, "grouped page valid");
        expect_ev(8'd2, 8'd2, 8'd0, 8'd0, "grouped: CURSOR group 0");
        check(wait_page === 1'b0, "valid SET_PAGE leaves WAIT_PAGE");
        expect_ev_dt(8'd2, 8'd2, 8'd0, 8'd1, 50, "grouped: group 1 after dwell");

        // 1-item group selects directly
        press(5);
        expect_ev(8'd3, 8'd2, 8'd4, 8'd0, "grouped: 1-item group -> SELECT item 4");

        // a new page arrives (same groups were cleared -> must restage)
        set_page(8'd3, 8'd10, 8'd3, 1'b0, "groups must be restaged after a commit");
        set_group(4'd0, 8'd0, 8'd4);
        set_group(4'd1, 8'd4, 8'd1);
        set_group(4'd2, 8'd5, 8'd5);
        set_page(8'd3, 8'd10, 8'd3, 1'b1, "grouped page token 3");
        expect_ev(8'd2, 8'd3, 8'd0, 8'd0, "token 3: CURSOR group 0");

        // short at group 0 -> ITEM level at item 0, dwell
        press(5);
        expect_ev(8'd2, 8'd3, 8'd1, 8'd0, "enter group 0 at item 0");
        expect_ev_dt(8'd2, 8'd3, 8'd1, 8'd1, 50, "item level: first-item dwell");
        expect_ev_dt(8'd2, 8'd3, 8'd1, 8'd2, 30, "item 2");
        expect_ev_dt(8'd2, 8'd3, 8'd1, 8'd3, 30, "item 3");
        expect_ev_dt(8'd2, 8'd3, 8'd1, 8'd0, 30, "wrap inside group 0");
        expect_ev(8'd2, 8'd3, 8'd1, 8'd1, "item 1 (pass 2)");
        expect_ev(8'd2, 8'd3, 8'd1, 8'd2, "item 2 (pass 2)");
        expect_ev(8'd2, 8'd3, 8'd1, 8'd3, "item 3 (pass 2)");
        expect_ev_dt(8'd2, 8'd3, 8'd0, 8'd0, 30,
                     "max_loops at ITEM level -> back to GROUP level on group 0");
        expect_ev_dt(8'd2, 8'd3, 8'd0, 8'd1, 50, "group 1");
        expect_ev_dt(8'd2, 8'd3, 8'd0, 8'd2, 30, "group 2");

        // enter group 2 (items 5..9), check the dwell on its first item
        press(5);
        expect_ev(8'd2, 8'd3, 8'd1, 8'd5, "enter group 2 at item 5");
        expect_ev_dt(8'd2, 8'd3, 8'd1, 8'd6, 50, "group 2: dwell on item 5");

        // switch held pauses scanning: rejected press (accept raised to 20)
        accept_t = 6'd20;
        wait_ticks(5);
        press(15);
        expect_ev_dt(8'd2, 8'd3, 8'd1, 8'd7, 45, "scan paused while held (30 + 15)");
        accept_t = 6'd1;

        // long press at ITEM level -> GROUP level on that group
        press(35);
        expect_ev(8'd2, 8'd3, 8'd0, 8'd2, "long press at ITEM -> GROUP 2");
        expect_ev_dt(8'd2, 8'd3, 8'd0, 8'd0, 30, "group wrap 2 -> 0");

        // long press at GROUP level -> BACK
        press(35);
        expect_ev(8'd4, 8'd3, 8'd0, 8'd0, "long press at GROUP -> BACK");
        check(wait_page === 1'b1, "WAIT_PAGE after BACK");
        expect_ev_dt(8'd2, 8'd3, 8'd0, 8'd0, 300, "grouped: fallback to GROUP level start");

        // max_loops at top level of a grouped page -> IDLE once
        n_idle = 0;
        for (j = 0; j < 12; j = j + 1) begin
            expect_ev(8'd2, 8'd3, 8'd0, (j + 1) % 3, "grouped: top-level scanning");
            if (rd < n_ev && lt[rd] == 8'd10) begin
                expect_ev(8'd10, 8'd3, 8'd0, 8'd0, "grouped: IDLE");
                n_idle = n_idle + 1;
                check(j == 5, "IDLE after exactly 2 full passes (6 steps)");
            end
        end
        check(n_idle == 1, "IDLE sent exactly once in 4 passes");

        //---------------------------------------------------------------------
        // Invalid SET_PAGE keeps the old page
        //---------------------------------------------------------------------
        set_group(4'd0, 8'd0, 8'd2);
        set_page(8'd4, 8'd10, 8'd2, 1'b0, "G=2 with group 1 undefined -> invalid");
        check(token === 8'd3 && page_valid === 1'b1, "old page kept after invalid SET_PAGE");
        expect_ev(8'd2, 8'd3, 8'd0, 8'd1, "old page keeps scanning");

        //---------------------------------------------------------------------
        // Onboard buttons
        //---------------------------------------------------------------------
        pulse_back;
        expect_ev(8'd4, 8'd3, 8'd1, 8'd0, "BTNL at GROUP level (= long press) -> BACK source 1");
        pulse_back;
        expect_quiet(20, "BTNL in WAIT_PAGE ignored");
        pulse_emerg;
        expect_ev(8'd5, 8'd1, 8'd1, 8'd0, "BTNR -> EMERGENCY(1, source 1) even in WAIT_PAGE");
        check(emerg_latched === 1'b1, "emergency latched");
        pulse_clear;
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "EMERGENCY_CLEAR -> EMERGENCY(0, 2)");
        check(emerg_latched === 1'b0, "latch cleared");

        //---------------------------------------------------------------------
        // Very long press: fires while held, rest ignored, enters WAIT_PAGE
        //---------------------------------------------------------------------
        set_page(8'd5, 8'd4, 8'd1, 1'b1, "G=1 page with staged group 0 (flat)");
        expect_ev(8'd2, 8'd5, 8'd1, 8'd0, "G=1 is flat: ITEM level");
        @(negedge clk) sw = 1'b1;
        repeat (80) @(posedge tick);
        repeat (3) @(negedge clk);
        expect_ev(8'd5, 8'd1, 8'd0, 8'd0, "very long -> EMERGENCY(1, 0) while held");
        check(sw === 1'b1 && emerg_latched === 1'b1 && wait_page === 1'b1,
              "fired before release, latched, WAIT_PAGE");
        repeat (20) @(posedge tick);
        @(negedge clk) sw = 1'b0;
        expect_quiet(50, "release after very long ignored");
        pulse_clear;
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "clear");

        //---------------------------------------------------------------------
        // Simultaneous clear and raise: clear first, raise next clock
        //---------------------------------------------------------------------
        @(negedge clk) begin emerg_clear = 1'b1; btn_emerg = 1'b1; end
        @(negedge clk) begin emerg_clear = 1'b0; btn_emerg = 1'b0; end
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "simultaneous: clear reported first");
        expect_ev(8'd5, 8'd1, 8'd1, 8'd0, "simultaneous: raise reported next");
        @(negedge clk);
        check(emerg_latched === 1'b1, "simultaneous: emergency wins (latched)");
        pulse_clear;
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "clear again");
        expect_ev(8'd2, 8'd5, 8'd1, 8'd0, "fallback after emergency WAIT_PAGE");

        //---------------------------------------------------------------------
        // Host PAUSE: cursor frozen, presses ignored, emergency still works
        //---------------------------------------------------------------------
        @(negedge clk) paused = 1'b1;
        press(5);
        press(35);
        pulse_back;
        expect_quiet(150, "paused: no scanning, presses and BTNL ignored");
        @(negedge clk) sw = 1'b1;
        repeat (80) @(posedge tick);
        repeat (3) @(negedge clk);
        expect_ev(8'd5, 8'd1, 8'd0, 8'd0, "paused: very long still raises EMERGENCY");
        @(negedge clk) sw = 1'b0;
        pulse_clear;
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "clear while paused");
        @(negedge clk) paused = 1'b0;
        expect_ev(8'd2, 8'd5, 8'd1, 8'd0, "resume: fallback cursor after WAIT_PAGE");
        expect_ev_dt(8'd2, 8'd5, 8'd1, 8'd1, 50, "resume: scanning again");

        //---------------------------------------------------------------------
        // New page commits while the switch is held: that press is ignored
        //---------------------------------------------------------------------
        @(negedge clk) sw = 1'b1;
        repeat (3) @(posedge tick);
        set_page(8'd6, 8'd2, 8'd0, 1'b1, "page during press");
        expect_ev(8'd2, 8'd6, 8'd1, 8'd0, "token 6 CURSOR");
        @(negedge clk) sw = 1'b0;
        expect_quiet(20, "press spanning a commit is ignored");

        //---------------------------------------------------------------------
        // v3 board buttons (§3.2): token 7, N=8, groups (0,3) (3,1) (4,4)
        //---------------------------------------------------------------------
        set_group(4'd0, 8'd0, 8'd3);
        set_group(4'd1, 8'd3, 8'd1);
        set_group(4'd2, 8'd4, 8'd4);
        set_page(8'd7, 8'd8, 8'd3, 1'b1, "buttons page token 7");
        expect_ev(8'd2, 8'd7, 8'd0, 8'd0, "btn: CURSOR group 0");
        wait_ticks(10);
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd1, "BTND -> group 1");
        expect_ev_dt(8'd2, 8'd7, 8'd0, 8'd2, 30, "BTND restarted the timer: full period");
        wait_ticks(10);
        pulse_prev;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd1, "BTNU -> group 1");
        pulse_prev;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd0, "BTNU -> group 0");
        expect_ev_dt(8'd2, 8'd7, 8'd0, 8'd1, 50, "BTNU to position 0: dwell before auto step");
        pulse_prev;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd0, "BTNU -> group 0");
        pulse_prev;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd2, "BTNU wraps group 0 -> 2");
        pulse_sel;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd4, "BTNC (= short press) enters group 2 at item 4");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd5, "BTND item 5");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd6, "BTND item 6");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd7, "BTND item 7");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd4, "BTND wraps inside the group 7 -> 4");
        pulse_prev;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd7, "BTNU wraps inside the group 4 -> 7");
        pulse_back;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd2, "BTNL (= long press) in a group -> GROUP 2");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd0, "BTND wraps group 2 -> 0");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd0, 8'd1, "BTND -> group 1 (1 item)");
        pulse_sel;
        expect_ev(8'd3, 8'd7, 8'd3, 8'd1, "BTNC on a 1-item group -> SELECT item 3 source 1");
        check(wait_page === 1'b1, "WAIT_PAGE after button SELECT");
        pulse_next; pulse_prev; pulse_sel; pulse_back;
        expect_quiet(30, "BTND/BTNU/BTNC/BTNL ignored in WAIT_PAGE");
        pulse_emerg;
        expect_ev(8'd5, 8'd1, 8'd1, 8'd0, "BTNR works in WAIT_PAGE");
        pulse_clear;
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "clear");
        expect_ev(8'd2, 8'd7, 8'd0, 8'd0, "fallback to group 0");
        pulse_sel;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd0, "BTNC enters group 0");
        pulse_next;
        expect_ev(8'd2, 8'd7, 8'd1, 8'd1, "BTND item 1");
        pulse_sel;
        expect_ev(8'd3, 8'd7, 8'd1, 8'd1, "BTNC at ITEM level -> SELECT item 1 source 1");
        expect_ev_dt(8'd2, 8'd7, 8'd0, 8'd0, 300, "fallback after button SELECT");
        pulse_back;
        expect_ev(8'd4, 8'd7, 8'd1, 8'd0, "BTNL at GROUP level -> BACK source 1");

        // buttons ignored while paused; BTNR still works
        set_group(4'd0, 8'd0, 8'd3);
        set_group(4'd1, 8'd3, 8'd1);
        set_group(4'd2, 8'd4, 8'd4);
        set_page(8'd8, 8'd8, 8'd3, 1'b1, "page token 8");
        expect_ev(8'd2, 8'd8, 8'd0, 8'd0, "token 8 group 0");
        @(negedge clk) paused = 1'b1;
        pulse_next; pulse_prev; pulse_sel; pulse_back;
        expect_quiet(100, "BTND/BTNU/BTNC/BTNL ignored while paused");
        pulse_emerg;
        expect_ev(8'd5, 8'd1, 8'd1, 8'd0, "BTNR works while paused");
        pulse_clear;
        expect_ev(8'd5, 8'd0, 8'd2, 8'd0, "clear");
        @(negedge clk) paused = 1'b0;

        // a button resets the max_loops count (max_loops 2, flat N=3)
        set_page(8'd9, 8'd3, 8'd0, 1'b1, "flat page token 9");
        expect_ev(8'd2, 8'd9, 8'd1, 8'd0, "token 9 item 0");
        for (j = 0; j < 5; j = j + 1)
            expect_ev(8'd2, 8'd9, 8'd1, (j + 1) % 3, "token 9 auto steps (5 of 6)");
        pulse_next;
        expect_ev(8'd2, 8'd9, 8'd1, 8'd0, "BTND: item 2 -> 0, restarts max_loops");
        n_idle = 0;
        for (j = 0; j < 6; j = j + 1) begin
            expect_ev(8'd2, 8'd9, 8'd1, (j + 1) % 3, "token 9 steps after the button");
            if (rd < n_ev && lt[rd] == 8'd10) begin
                expect_ev(8'd10, 8'd9, 8'd0, 8'd0, "IDLE");
                n_idle = n_idle + 1;
                check(j == 5, "IDLE only after 2 full passes counted from the button");
            end
        end
        check(n_idle == 1, "exactly one IDLE after the button");

        // scan_period 0: no auto-advance, no max_loops / IDLE, buttons move
        @(negedge clk) scan_period = 9'd0;
        set_page(8'd10, 8'd3, 8'd0, 1'b1, "flat page token 10, period 0");
        expect_ev(8'd2, 8'd10, 8'd1, 8'd0, "period 0: CURSOR on commit");
        expect_quiet(400, "period 0: no auto-advance, no IDLE");
        pulse_next;
        expect_ev(8'd2, 8'd10, 8'd1, 8'd1, "period 0: BTND moves the cursor");
        expect_quiet(300, "period 0: still no auto-advance");
        @(negedge clk) scan_period = 9'd3;
        expect_ev(8'd2, 8'd10, 8'd1, 8'd2, "period back to 3: scanning resumes");

        //---------------------------------------------------------------------
        // Disable (standalone): page dropped, no events, no emergency
        //---------------------------------------------------------------------
        @(negedge clk) enable = 1'b0;
        @(negedge clk);
        check(page_valid === 1'b0, "disable drops the page");
        press(5);
        @(negedge clk) sw = 1'b1;
        repeat (85) @(posedge tick);
        @(negedge clk) sw = 1'b0;
        pulse_emerg;
        pulse_next; pulse_sel; pulse_back;
        expect_quiet(120, "disabled: no events (switch or buttons)");
        @(negedge clk) enable = 1'b1;
        expect_quiet(50, "enabled without page: no events");

        if (errors == 0) $display("TEST PASSED (%0d checks)", checks);
        else             $display("TEST FAILED (%0d errors in %0d checks)", errors, checks);
        $finish;
    end

    // watchdog
    initial begin
        #50_000_000;
        $display("TEST FAILED (timeout)");
        $finish;
    end

endmodule

`default_nettype wire
