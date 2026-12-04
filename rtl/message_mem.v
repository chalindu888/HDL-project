`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// message_mem
//   Combinational ROM of predefined assistive messages.
//   4 categories x 6 messages = 24 messages.
//
//   msg_id   : {category, index} as two hex digits, e.g. 8'h21 = HEALTH #1.
//              8'hFF for an unused address.
//   msg_text : 16 ASCII characters, first character in bits [127:120].
//              Every string literal below is padded to exactly 16 characters.
//-----------------------------------------------------------------------------
module message_mem (
    input  wire [1:0]   category,   // 0 BASIC, 1 NEEDS, 2 HEALTH, 3 EMERGENCY
    input  wire [2:0]   msg_index,  // 0..5
    output reg  [7:0]   msg_id,
    output reg  [127:0] msg_text,
    output reg          msg_valid
);

    always @* begin
        msg_valid = 1'b1;
        msg_id    = {2'b00, category, 1'b0, msg_index};

        case ({category, msg_index})
            // BASIC
            {2'd0, 3'd0}: msg_text = "YES             ";
            {2'd0, 3'd1}: msg_text = "NO              ";
            {2'd0, 3'd2}: msg_text = "HELLO           ";
            {2'd0, 3'd3}: msg_text = "THANK YOU       ";
            {2'd0, 3'd4}: msg_text = "PLEASE          ";
            {2'd0, 3'd5}: msg_text = "GOODBYE         ";

            // NEEDS
            {2'd1, 3'd0}: msg_text = "I NEED WATER    ";
            {2'd1, 3'd1}: msg_text = "I AM HUNGRY     ";
            {2'd1, 3'd2}: msg_text = "I NEED TOILET   ";
            {2'd1, 3'd3}: msg_text = "I WANT TO REST  ";
            {2'd1, 3'd4}: msg_text = "I AM TOO HOT    ";
            {2'd1, 3'd5}: msg_text = "I AM TOO COLD   ";

            // HEALTH
            {2'd2, 3'd0}: msg_text = "I AM IN PAIN    ";
            {2'd2, 3'd1}: msg_text = "I FEEL SICK     ";
            {2'd2, 3'd2}: msg_text = "I FEEL DIZZY    ";
            {2'd2, 3'd3}: msg_text = "NEED MEDICINE   ";
            {2'd2, 3'd4}: msg_text = "HEADACHE        ";
            {2'd2, 3'd5}: msg_text = "I FEEL BETTER   ";

            // EMERGENCY (index 0 is shown first on an emergency press)
            {2'd3, 3'd0}: msg_text = "HELP ME NOW     ";
            {2'd3, 3'd1}: msg_text = "CALL A DOCTOR   ";
            {2'd3, 3'd2}: msg_text = "CANNOT BREATHE  ";
            {2'd3, 3'd3}: msg_text = "CHEST PAIN      ";
            {2'd3, 3'd4}: msg_text = "I HAVE FALLEN   ";
            {2'd3, 3'd5}: msg_text = "CALL MY FAMILY  ";

            default: begin
                msg_text  = "                ";
                msg_id    = 8'hFF;
                msg_valid = 1'b0;
            end
        endcase
    end

endmodule

`default_nettype wire
