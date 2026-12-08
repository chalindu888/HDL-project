`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// tb_vga_sync : self-checking test of the 640x480 timing
//-----------------------------------------------------------------------------
module tb_vga_sync;

    reg clk   = 1'b0;
    reg rst_n = 1'b0;
    always #5 clk = ~clk;                       // 100 MHz

    wire [9:0] px, py;
    wire       video_on, hsync, vsync;

    vga_sync dut (
        .clk (clk), .rst_n (rst_n), .px (px), .py (py),
        .video_on (video_on), .hsync (hsync), .vsync (vsync)
    );

    integer cycles      = 0;
    integer visible     = 0;
    integer hsync_low   = 0;
    integer vsync_low   = 0;
    integer errors      = 0;

    task check;
        input integer actual;
        input integer expected;
        input [127:0] name;
        begin
            if (actual !== expected) begin
                errors = errors + 1;
                $display("FAIL: %0s = %0d, expected %0d", name, actual, expected);
            end
        end
    endtask

    initial begin
        repeat (4) @(negedge clk);
        rst_n = 1'b1;

        // exactly one frame: 800 x 525 pixels x 4 clocks
        for (cycles = 0; cycles < 800*525*4; cycles = cycles + 1) begin
            if (video_on) visible   = visible + 1;
            if (!hsync)   hsync_low = hsync_low + 1;
            if (!vsync)   vsync_low = vsync_low + 1;
            @(negedge clk);
        end

        check(visible,   640*480*4, "visible");
        check(hsync_low, 96*525*4,  "hsync_low");
        check(vsync_low, 2*800*4,   "vsync_low");
        check(px,        0,         "px wrap");
        check(py,        0,         "py wrap");

        if (errors == 0) $display("TEST PASSED");
        else             $display("TEST FAILED (%0d errors)", errors);
        $finish;
    end

endmodule

`default_nettype wire
