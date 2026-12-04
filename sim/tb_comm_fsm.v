`timescale 1ns / 1ps
//-----------------------------------------------------------------------------
// tb_comm_fsm : self-checking testbench for comm_fsm + message_mem
//   Button inputs are driven as already-debounced levels.
//-----------------------------------------------------------------------------
module tb_comm_fsm;

    localparam [1:0] MAIN_MENU = 2'd0,
                     CAT_MENU  = 2'd1,
                     MSG_VIEW  = 2'd2,
                     EMERGENCY = 2'd3;

    // Button bit positions
    localparam [4:0] B_DOWN   = 5'b00001,
                     B_UP     = 5'b00010,
                     B_SELECT = 5'b00100,
                     B_BACK   = 5'b01000,
                     B_EMERG  = 5'b10000;

    reg        clk   = 1'b0;
    reg        rst_n = 1'b0;
    reg  [4:0] btn   = 5'b0;

    wire [1:0]   state;
    wire [1:0]   category;
    wire [2:0]   msg_index;
    wire         msg_active;
    wire         emergency_active;
    wire [7:0]   msg_id;
    wire [127:0] msg_text;
    wire         msg_valid;

    integer errors = 0;
    integer checks = 0;
    integer c, m, k;

    always #5 clk = ~clk;   // 100 MHz

    comm_fsm dut (
        .clk              (clk),
        .rst_n            (rst_n),
        .btn_down         (btn[0]),
        .btn_up           (btn[1]),
        .btn_select       (btn[2]),
        .btn_back         (btn[3]),
        .btn_emergency    (btn[4]),
        .state            (state),
        .category         (category),
        .msg_index        (msg_index),
        .msg_active       (msg_active),
        .emergency_active (emergency_active)
    );

    message_mem u_mem (
        .category  (category),
        .msg_index (msg_index),
        .msg_id    (msg_id),
        .msg_text  (msg_text),
        .msg_valid (msg_valid)
    );

    // Press one or more buttons, hold for several cycles, then release.
    task press(input [4:0] mask);
        begin
            @(negedge clk) btn = mask;
            repeat (4) @(negedge clk);
            btn = 5'b0;
            repeat (2) @(negedge clk);
        end
    endtask

    task check(input [1:0] exp_state, input [1:0] exp_cat,
               input [2:0] exp_msg, input [255:0] label);
        reg exp_emerg, exp_active;
        begin
            checks     = checks + 1;
            exp_emerg  = (exp_state == EMERGENCY);
            exp_active = (exp_state == MSG_VIEW) || exp_emerg;
            if (state !== exp_state || category !== exp_cat ||
                msg_index !== exp_msg || emergency_active !== exp_emerg ||
                msg_active !== exp_active) begin
                errors = errors + 1;
                $display("FAIL [%0s] t=%0t: got state=%0d cat=%0d msg=%0d emerg=%b active=%b, expected state=%0d cat=%0d msg=%0d",
                         label, $time, state, category, msg_index,
                         emergency_active, msg_active,
                         exp_state, exp_cat, exp_msg);
            end
        end
    endtask

    task check_text(input [127:0] exp_text, input [7:0] exp_id);
        begin
            checks = checks + 1;
            if (msg_text !== exp_text || msg_id !== exp_id || msg_valid !== 1'b1) begin
                errors = errors + 1;
                $display("FAIL t=%0t: got id=%h text='%s' valid=%b, expected id=%h text='%s'",
                         $time, msg_id, msg_text, msg_valid, exp_id, exp_text);
            end
        end
    endtask

    task apply_reset;
        begin
            rst_n = 1'b0;
            btn   = 5'b0;
            repeat (3) @(negedge clk);
            rst_n = 1'b1;
            repeat (2) @(negedge clk);
        end
    endtask

    initial begin
        $dumpfile("tb_comm_fsm.vcd");
        $dumpvars(0, tb_comm_fsm);

        // ---- Reset ----
        apply_reset;
        check(MAIN_MENU, 2'd0, 3'd0, "reset");
        check_text("YES             ", 8'h00);

        // ---- Category navigation with wrap-around ----
        press(B_UP);     check(MAIN_MENU, 2'd3, 3'd0, "cat wrap up");
        press(B_DOWN);   check(MAIN_MENU, 2'd0, 3'd0, "cat wrap down");
        press(B_DOWN);   check(MAIN_MENU, 2'd1, 3'd0, "cat down");
        press(B_BACK);   check(MAIN_MENU, 2'd1, 3'd0, "back at top");

        // ---- Message selection ----
        press(B_SELECT); check(CAT_MENU, 2'd1, 3'd0, "enter category");
        press(B_UP);     check(CAT_MENU, 2'd1, 3'd5, "msg wrap up");
        press(B_DOWN);   check(CAT_MENU, 2'd1, 3'd0, "msg wrap down");
        press(B_DOWN);   check(CAT_MENU, 2'd1, 3'd1, "msg down");
        press(B_SELECT); check(MSG_VIEW, 2'd1, 3'd1, "view message");
        check_text("I AM HUNGRY     ", 8'h11);
        press(B_DOWN);   check(MSG_VIEW, 2'd1, 3'd1, "view ignores down");
        press(B_BACK);   check(CAT_MENU, 2'd1, 3'd1, "back to category");
        press(B_BACK);   check(MAIN_MENU, 2'd1, 3'd1, "back to main");

        // ---- A held button acts only once ----
        @(negedge clk) btn = B_DOWN;
        repeat (20) @(negedge clk);
        check(MAIN_MENU, 2'd2, 3'd1, "held button");
        btn = 5'b0;
        repeat (2) @(negedge clk);

        // ---- Emergency override from every state ----
        apply_reset;
        press(B_EMERG);  check(EMERGENCY, 2'd3, 3'd0, "emerg from main");
        check_text("HELP ME NOW     ", 8'h30);
        press(B_SELECT); check(EMERGENCY, 2'd3, 3'd0, "emerg ignores sel");
        press(B_DOWN);   check(EMERGENCY, 2'd3, 3'd1, "emerg next msg");
        check_text("CALL A DOCTOR   ", 8'h31);
        press(B_EMERG);  check(EMERGENCY, 2'd3, 3'd0, "emerg re-press");
        press(B_BACK);   check(MAIN_MENU, 2'd0, 3'd0, "leave emergency");

        press(B_SELECT);
        press(B_DOWN);   check(CAT_MENU, 2'd0, 3'd1, "setup cat menu");
        press(B_EMERG);  check(EMERGENCY, 2'd3, 3'd0, "emerg from cat");
        press(B_BACK);

        press(B_SELECT);
        press(B_SELECT); check(MSG_VIEW, 2'd0, 3'd0, "setup msg view");
        press(B_EMERG);  check(EMERGENCY, 2'd3, 3'd0, "emerg from view");

        // ---- Emergency wins over simultaneous presses ----
        apply_reset;
        press(B_EMERG | B_BACK | B_SELECT | B_UP | B_DOWN);
        check(EMERGENCY, 2'd3, 3'd0, "emerg priority");

        // ---- Emergency takes effect on the first clock edge ----
        apply_reset;
        @(negedge clk) btn = B_EMERG;
        @(negedge clk) check(EMERGENCY, 2'd3, 3'd0, "emerg latency");
        btn = 5'b0;

        // ---- Asynchronous reset from a non-idle state ----
        #2 rst_n = 1'b0;
        #1 check(MAIN_MENU, 2'd0, 3'd0, "async reset");
        apply_reset;

        // ---- Every message is valid, has the right ID and a full string ----
        for (c = 0; c < 4; c = c + 1) begin
            apply_reset;
            for (k = 0; k < c; k = k + 1) press(B_DOWN);
            press(B_SELECT);
            for (m = 0; m < 6; m = m + 1) begin
                checks = checks + 1;
                if (msg_valid !== 1'b1 || msg_id !== c * 16 + m) begin
                    errors = errors + 1;
                    $display("FAIL: cat=%0d msg=%0d id=%h valid=%b", c, m, msg_id, msg_valid);
                end
                // A literal shorter than 16 characters is zero-padded
                for (k = 0; k < 16; k = k + 1) begin
                    if (msg_text[k*8 +: 8] < 8'h20) begin
                        errors = errors + 1;
                        $display("FAIL: cat=%0d msg=%0d text is not 16 characters", c, m);
                        k = 16;
                    end
                end
                $display("  id=%h  '%s'", msg_id, msg_text);
                press(B_DOWN);
            end
        end

        // ---- Summary ----
        if (errors == 0) $display("TEST PASSED (%0d checks)", checks);
        else             $display("TEST FAILED (%0d errors, %0d checks)", errors, checks);
        $finish;
    end

endmodule
