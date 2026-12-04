`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// comm_fsm
//   Menu navigation for the assistive communication device.
//
//   State        UP / DOWN                  SELECT      BACK
//   ----------   -------------------------  ----------  ----------
//   MAIN_MENU    previous / next category   CAT_MENU    -
//   CAT_MENU     previous / next message    MSG_VIEW    MAIN_MENU
//   MSG_VIEW     -                          -           CAT_MENU
//   EMERGENCY    previous / next message    -           MAIN_MENU
//
//   EMERGENCY button: from ANY state, jump to EMERGENCY and show the first
//   emergency message.
//
//   Inputs are debounced levels; each action fires once, on the rising edge.
//   If several buttons rise in the same cycle, the priority is:
//   EMERGENCY > BACK > SELECT > UP > DOWN.
//-----------------------------------------------------------------------------
module comm_fsm #(
    parameter integer MSGS_PER_CAT = 6   // 1..8; must match message_mem
) (
    input  wire       clk,
    input  wire       rst_n,            // active-low asynchronous reset

    input  wire       btn_up,
    input  wire       btn_down,
    input  wire       btn_select,
    input  wire       btn_back,
    input  wire       btn_emergency,

    output reg  [1:0] state,
    output reg  [1:0] category,
    output reg  [2:0] msg_index,
    output wire       msg_active,       // a message is being "spoken"
    output wire       emergency_active
);

    // State encoding
    localparam [1:0] MAIN_MENU = 2'd0,
                     CAT_MENU  = 2'd1,
                     MSG_VIEW  = 2'd2,
                     EMERGENCY = 2'd3;

    // Category encoding (see message_mem)
    localparam [1:0] CAT_BASIC     = 2'd0,
                     CAT_EMERGENCY = 2'd3;

    localparam [2:0] LAST_MSG = MSGS_PER_CAT - 1;

    //-------------------------------------------------------------------------
    // Rising-edge pulse detection
    //-------------------------------------------------------------------------
    wire [4:0] btn = {btn_emergency, btn_back, btn_select, btn_up, btn_down};
    reg  [4:0] btn_prev;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) btn_prev <= 5'b0;
        else        btn_prev <= btn;
    end

    wire [4:0] rise = btn & ~btn_prev;

    wire emergency_p = rise[4];
    wire back_p      = rise[3];
    wire select_p    = rise[2];
    wire up_p        = rise[1];
    wire down_p      = rise[0];

    // Wrap-around message stepping
    wire [2:0] msg_next = (msg_index == LAST_MSG) ? 3'd0     : msg_index + 3'd1;
    wire [2:0] msg_prev = (msg_index == 3'd0)     ? LAST_MSG : msg_index - 3'd1;

    //-------------------------------------------------------------------------
    // State and selection registers
    //-------------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state     <= MAIN_MENU;
            category  <= CAT_BASIC;
            msg_index <= 3'd0;
        end else if (emergency_p) begin
            state     <= EMERGENCY;
            category  <= CAT_EMERGENCY;
            msg_index <= 3'd0;
        end else begin
            case (state)
                MAIN_MENU: begin
                    if (back_p) begin
                        // already at the top level
                    end else if (select_p) begin
                        state     <= CAT_MENU;
                        msg_index <= 3'd0;
                    end else if (up_p) begin
                        category <= category - 2'd1;   // wraps 0 -> 3
                    end else if (down_p) begin
                        category <= category + 2'd1;   // wraps 3 -> 0
                    end
                end

                CAT_MENU: begin
                    if      (back_p)   state     <= MAIN_MENU;
                    else if (select_p) state     <= MSG_VIEW;
                    else if (up_p)     msg_index <= msg_prev;
                    else if (down_p)   msg_index <= msg_next;
                end

                MSG_VIEW: begin
                    if (back_p) state <= CAT_MENU;
                end

                EMERGENCY: begin
                    if (back_p) begin
                        state     <= MAIN_MENU;
                        category  <= CAT_BASIC;
                        msg_index <= 3'd0;
                    end else if (select_p) begin
                        // no action: the message is already being shown
                    end else if (up_p) begin
                        msg_index <= msg_prev;
                    end else if (down_p) begin
                        msg_index <= msg_next;
                    end
                end

                default: state <= MAIN_MENU;
            endcase
        end
    end

    assign emergency_active = (state == EMERGENCY);
    assign msg_active       = (state == MSG_VIEW) || (state == EMERGENCY);

endmodule

`default_nettype wire
