`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// tb_switch_input : self-checking testbench for switch_input.
//   The tick is driven directly by the testbench so hold times are exact.
//-----------------------------------------------------------------------------
module tb_switch_input;

    reg        clk = 1'b0;
    reg        rst_n = 1'b0;
    reg        tick = 1'b0;
    reg        sw = 1'b0;
    reg [5:0]  accept_t = 6'd3;
    reg [4:0]  long_t   = 5'd1;     // 10 ticks
    reg [6:0]  vlong_t  = 7'd2;     // 20 ticks

    wire        ev_valid;
    wire [2:0]  ev_code;
    wire [15:0] ev_held;

    integer errors = 0;
    integer checks = 0;

    // event log
    reg [2:0]  log_code [0:255];
    reg [15:0] log_held [0:255];
    integer    n_ev = 0;
    integer    rd = 0;

    always #5 clk = ~clk;

    switch_input dut (
        .clk (clk), .rst_n (rst_n), .tick (tick), .sw (sw),
        .accept_t (accept_t), .long_t (long_t), .vlong_t (vlong_t),
        .ev_valid (ev_valid), .ev_code (ev_code), .ev_held (ev_held)
    );

    always @(posedge clk) begin
        if (ev_valid) begin
            log_code[n_ev] <= ev_code;
            log_held[n_ev] <= ev_held;
            n_ev <= n_ev + 1;
        end
    end

    task do_tick;
        begin
            @(negedge clk) tick = 1'b1;
            @(negedge clk) tick = 1'b0;
            repeat (2) @(negedge clk);
        end
    endtask

    // hold the switch for exactly k ticks, then release
    task press(input integer k);
        integer j;
        begin
            @(negedge clk) sw = 1'b1;
            repeat (3) @(negedge clk);
            for (j = 0; j < k; j = j + 1) do_tick;
            @(negedge clk) sw = 1'b0;
            repeat (4) @(negedge clk);
        end
    endtask

    task expect_ev(input [2:0] code, input [15:0] held, input [255:0] label);
        begin
            checks = checks + 1;
            if (rd >= n_ev) begin
                errors = errors + 1;
                $display("FAIL %0s: no event (expected code %0d held %0d)", label, code, held);
            end else begin
                if (log_code[rd] !== code || log_held[rd] !== held) begin
                    errors = errors + 1;
                    $display("FAIL %0s: got code %0d held %0d, expected %0d/%0d",
                             label, log_code[rd], log_held[rd], code, held);
                end
                rd = rd + 1;
            end
        end
    endtask

    task expect_no_more(input [255:0] label);
        begin
            checks = checks + 1;
            if (rd != n_ev) begin
                errors = errors + 1;
                $display("FAIL %0s: %0d unexpected event(s), next code %0d",
                         label, n_ev - rd, log_code[rd]);
                rd = n_ev;
            end
        end
    endtask

    integer j;

    initial begin
        $dumpfile("tb_switch_input.vcd");
        $dumpvars(0, tb_switch_input);

        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);

        // ticks without a press: nothing
        do_tick; do_tick;
        expect_no_more("idle");

        press(0);
        expect_ev(3'd1, 16'd0, "down 0");
        expect_ev(3'd5, 16'd0, "rejected 0");

        press(2);
        expect_ev(3'd1, 16'd0, "down 2");
        expect_ev(3'd5, 16'd2, "rejected 2 (accept-1)");

        press(3);
        expect_ev(3'd1, 16'd0, "down 3");
        expect_ev(3'd2, 16'd3, "short 3 (= accept)");

        press(9);
        expect_ev(3'd1, 16'd0, "down 9");
        expect_ev(3'd2, 16'd9, "short 9 (long-1)");

        press(10);
        expect_ev(3'd1, 16'd0, "down 10");
        expect_ev(3'd6, 16'd10, "long_reached 10");
        expect_ev(3'd3, 16'd10, "long 10 (= long)");

        press(19);
        expect_ev(3'd1, 16'd0, "down 19");
        expect_ev(3'd6, 16'd10, "long_reached 19");
        expect_ev(3'd3, 16'd19, "long 19 (vlong-1)");
        expect_no_more("after 19");

        // very long: must fire while still held
        @(negedge clk) sw = 1'b1;
        repeat (3) @(negedge clk);
        for (j = 0; j < 20; j = j + 1) do_tick;
        expect_ev(3'd1, 16'd0, "down vlong");
        expect_ev(3'd6, 16'd10, "long_reached vlong");
        expect_ev(3'd4, 16'd20, "very_long fires while held");
        // keep holding: nothing more, and nothing on release
        for (j = 0; j < 15; j = j + 1) do_tick;
        @(negedge clk) sw = 1'b0;
        repeat (4) @(negedge clk);
        expect_no_more("rest of very long press ignored");

        // runtime threshold change
        accept_t = 6'd5;
        press(4);
        expect_ev(3'd1, 16'd0, "down acc5");
        expect_ev(3'd5, 16'd4, "rejected 4 with accept 5");
        press(5);
        expect_ev(3'd1, 16'd0, "down acc5b");
        expect_ev(3'd2, 16'd5, "short 5 with accept 5");

        // protocol defaults: accept 10, long 10 (100 ticks), vlong 30 (300)
        accept_t = 6'd10; long_t = 5'd10; vlong_t = 7'd30;
        press(99);
        expect_ev(3'd1, 16'd0, "down 99");
        expect_ev(3'd2, 16'd99, "short 99 default");
        press(299);
        expect_ev(3'd1, 16'd0, "down 299");
        expect_ev(3'd6, 16'd100, "long_reached 100 default");
        expect_ev(3'd3, 16'd299, "long 299 default");
        press(300);
        expect_ev(3'd1, 16'd0, "down 300");
        expect_ev(3'd6, 16'd100, "long_reached 300");
        expect_ev(3'd4, 16'd300, "very_long 300 default");
        expect_no_more("end");

        // reset in the middle of a press
        @(negedge clk) sw = 1'b1;
        repeat (3) @(negedge clk);
        rst_n = 1'b0;
        repeat (2) @(negedge clk);
        rst_n = 1'b1;
        @(negedge clk) sw = 1'b0;
        repeat (4) @(negedge clk);
        // down logged before the reset; after reset sw_d=0 so the high
        // level is seen as a new press: down, then release -> rejected
        expect_ev(3'd1, 16'd0, "down before reset");
        expect_ev(3'd1, 16'd0, "down after reset");
        expect_ev(3'd5, 16'd0, "rejected after reset");

        if (errors == 0) $display("TEST PASSED (%0d checks)", checks);
        else             $display("TEST FAILED (%0d errors in %0d checks)", errors, checks);
        $finish;
    end

endmodule

`default_nettype wire
