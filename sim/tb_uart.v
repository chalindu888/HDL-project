`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// tb_uart : uart_tx -> uart_rx loopback, framing error, false start.
//-----------------------------------------------------------------------------
module tb_uart;

    localparam integer CPB = 10;

    reg clk = 1'b0;
    reg rst_n = 1'b0;
    always #5 clk = ~clk;

    reg        tx_start = 1'b0;
    reg  [7:0] tx_data = 8'd0;
    wire       tx_ready;
    wire       txd;

    reg        use_tb_line = 1'b0;
    reg        tb_line = 1'b1;
    wire       line = use_tb_line ? tb_line : txd;

    wire [7:0] rx_data;
    wire       rx_valid, rx_ferr;

    uart_tx #(.CLKS_PER_BIT (CPB)) u_tx (
        .clk (clk), .rst_n (rst_n), .tx_start (tx_start), .tx_data (tx_data),
        .tx_ready (tx_ready), .txd (txd)
    );

    uart_rx #(.CLKS_PER_BIT (CPB)) u_rx (
        .clk (clk), .rst_n (rst_n), .rxd (line),
        .rx_data (rx_data), .rx_valid (rx_valid), .rx_ferr (rx_ferr)
    );

    reg [7:0] got [0:63];
    integer   n_got = 0;
    integer   n_ferr = 0;
    always @(posedge clk) begin
        if (rx_valid) begin got[n_got] <= rx_data; n_got <= n_got + 1; end
        if (rx_ferr)  n_ferr <= n_ferr + 1;
    end

    integer errors = 0;
    integer checks = 0;

    task check(input cond, input [511:0] label);
        begin
            checks = checks + 1;
            if (!cond) begin errors = errors + 1; $display("FAIL %0s", label); end
        end
    endtask

    // send through uart_tx (back to back: wait only for tx_ready)
    task send(input [7:0] b);
        begin
            @(negedge clk);
            while (!tx_ready) @(negedge clk);
            tx_data = b; tx_start = 1'b1;
            @(negedge clk) tx_start = 1'b0;
        end
    endtask

    // drive the rx line directly, with a chosen stop bit
    task drive(input [7:0] b, input stop);
        integer i;
        begin
            tb_line = 1'b0; repeat (CPB) @(negedge clk);
            for (i = 0; i < 8; i = i + 1) begin
                tb_line = b[i]; repeat (CPB) @(negedge clk);
            end
            tb_line = stop; repeat (CPB) @(negedge clk);
            tb_line = 1'b1; repeat (2 * CPB) @(negedge clk);
        end
    endtask

    reg [7:0] pattern [0:7];
    integer i, t0, t1;

    initial begin
        $dumpfile("tb_uart.vcd");
        $dumpvars(0, tb_uart);
        pattern[0] = 8'hA5; pattern[1] = 8'h00; pattern[2] = 8'hFF; pattern[3] = 8'h55;
        pattern[4] = 8'hAA; pattern[5] = 8'h81; pattern[6] = 8'h01; pattern[7] = 8'h7E;

        repeat (5) @(negedge clk);
        rst_n = 1'b1;
        repeat (5) @(negedge clk);
        check(txd === 1'b1, "tx idles high");

        // back-to-back bytes
        send(pattern[0]);
        for (i = 1; i < 8; i = i + 1) send(pattern[i]);
        while (!tx_ready) @(negedge clk);
        repeat (2 * CPB) @(negedge clk);

        check(n_got == 8, "loopback: 8 bytes received");
        for (i = 0; i < 8; i = i + 1)
            check(got[i] === pattern[i], "loopback: byte matches");
        check(n_ferr == 0, "loopback: no framing errors");

        // frame length: one byte takes 10 bit times
        @(negedge clk) begin tx_data = 8'h3C; tx_start = 1'b1; end
        @(negedge clk) tx_start = 1'b0;
        t0 = $time;
        while (!tx_ready) @(negedge clk);
        t1 = $time;
        check((t1 - t0) / 10 >= 10 * CPB - 2 && (t1 - t0) / 10 <= 10 * CPB + 1,
              "tx frame is 10 bit times");
        repeat (2 * CPB) @(negedge clk);
        check(got[8] === 8'h3C, "byte 0x3C received");

        // bad stop bit
        use_tb_line = 1'b1;
        drive(8'h5A, 1'b0);
        check(n_ferr == 1, "bad stop bit -> framing error");
        check(n_got == 9, "bad stop bit -> no byte");
        // good byte afterwards
        drive(8'hC3, 1'b1);
        check(n_got == 10 && got[9] === 8'hC3, "recovers after framing error");

        // false start: a glitch shorter than half a bit
        tb_line = 1'b0; repeat (CPB / 2 - 2) @(negedge clk);
        tb_line = 1'b1; repeat (3 * CPB) @(negedge clk);
        check(n_got == 10 && n_ferr == 1, "glitch is not a byte");
        drive(8'h81, 1'b1);
        check(n_got == 11 && got[10] === 8'h81, "byte after glitch");

        if (errors == 0) $display("TEST PASSED (%0d checks)", checks);
        else             $display("TEST FAILED (%0d errors in %0d checks)", errors, checks);
        $finish;
    end

endmodule

`default_nettype wire
