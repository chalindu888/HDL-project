`timescale 1ns / 1ps
//-----------------------------------------------------------------------------
// tb_voice : button presses -> comm_fsm -> voice_player
//   Checks which clip is spoken, when nothing is spoken, and that playback
//   ends. The sample rate is sped up so the simulation stays short.
//-----------------------------------------------------------------------------
module tb_voice;
    reg clk = 0, rst_n = 0, host = 0;
    always #5 clk = ~clk;

    reg [4:0] btn = 0;                 // {sos, back, select, up, down}
    wire [1:0] state, cat_id;
    wire [4:0] msg_id;
    wire       confirmed, emergency, pwm, playing;

    comm_fsm fsm (
        .clk(clk), .rst_n(rst_n),
        .btn_down(btn[0]), .btn_up(btn[1]), .btn_select(btn[2]),
        .btn_back(btn[3]), .btn_emergency(btn[4]),
        .state(state), .cat_id(cat_id), .msg_id(msg_id),
        .msg_confirmed(confirmed), .emergency_active(emergency));

    // run_all.py runs the simulation from sim/out
    voice_player #(
        .VOICE_BYTES(126440), .VOICE_FILE("../../rtl/mem/voice.mem"),
        .CLKS_PER_SAMPLE(2)
    ) dut (
        .clk(clk), .rst_n(rst_n), .state(state), .cat_id(cat_id),
        .msg_id(msg_id), .btn_select(btn[2]), .btn_sos(btn[4]),
        .host_mode(host), .pwm(pwm), .playing(playing));

    integer checks = 0, errors = 0, starts = 0;
    always @(posedge clk) if (dut.start) starts = starts + 1;

    task check(input ok, input [511:0] what);
        begin
            checks = checks + 1;
            if (!ok) begin
                errors = errors + 1;
                $display("FAILED: %0s (starts=%0d clip=%0d)", what, starts, dut.clip);
            end
        end
    endtask

    // Press one button and require 'n' new clips, the last being 'clip'
    task press(input integer b, input integer n, input integer clip,
               input [511:0] what);
        integer before;
        begin
            before = starts;
            @(negedge clk) btn[b] = 1;
            repeat (6) @(negedge clk);
            btn[b] = 0;
            repeat (6) @(negedge clk);
            check((n == 0) ? (starts == before) : (starts > before), what);
            if (n != 0) check(dut.clip == clip && playing, what);
        end
    endtask

    initial begin
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (20) @(negedge clk);
        check(starts == 0 && !playing, "silent after reset");

        press(0, 1, 25, "main menu DOWN says NEEDS");
        press(2, 1,  6, "open category says WATER");
        press(0, 1,  7, "DOWN says FOOD");
        press(1, 1,  6, "UP says WATER");
        press(2, 0,  0, "entering message view is silent");
        press(2, 1,  6, "OK confirms and says WATER");
        press(2, 1,  6, "OK again repeats");
        press(3, 1,  6, "BACK to list says WATER");
        press(3, 1, 25, "BACK to main menu says NEEDS");
        press(4, 1, 18, "SOS says I NEED HELP");
        press(4, 1, 18, "SOS again repeats");
        press(0, 1, 19, "DOWN in emergency says HELP");
        press(3, 1, 24, "BACK from emergency says BASIC");

        wait (!playing);
        repeat (4) @(negedge clk);
        check(dut.sample == 8'd128, "silence level after the clip");

        host = 1;
        press(0, 0, 0, "silent in host mode");
        check(!playing, "nothing playing in host mode");

        if (errors == 0) $display("TEST PASSED (%0d checks)", checks);
        else             $display("TEST FAILED (%0d errors)", errors);
        $finish;
    end
endmodule
