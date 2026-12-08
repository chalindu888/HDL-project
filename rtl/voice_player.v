`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// voice_player : speaks the board menu through the mono audio jack
//
//   What is spoken (board button mode only):
//     main menu          the highlighted category name, when it changes
//     message list       the highlighted message, when it changes
//     message view       the message, each time OK confirms or repeats it
//     emergency          the highlighted message; SOS again repeats it
//   A new clip cuts off the old one. Nothing is spoken just after reset, and
//   host mode is silent because the PC speaks there.
//
//   Audio: 8 kHz 8-bit samples from block RAM, sent as PWM. The board filter
//   needs the PWM pin pulled low for 0 and released (high impedance) for 1,
//   so 'pwm' = 1 means "release"; the top level makes the open drain.
//-----------------------------------------------------------------------------
module voice_player #(
    parameter integer VOICE_BYTES     = 126440,
    parameter         VOICE_FILE      = "voice.mem",
    parameter integer CLKS_PER_SAMPLE = 12500        // 8 kHz at 100 MHz
) (
    input  wire       clk,
    input  wire       rst_n,

    input  wire [1:0] state,
    input  wire [1:0] cat_id,
    input  wire [4:0] msg_id,
    input  wire       btn_select,    // debounced level
    input  wire       btn_sos,       // debounced level
    input  wire       host_mode,

    output reg        pwm,
    output reg        playing
);

    localparam [1:0] S_MAIN_MENU = 2'd0,
                     S_MSG_VIEW  = 2'd2;

    //-------------------------------------------------------------------------
    // When to speak, and which clip
    //-------------------------------------------------------------------------
    // Clip 24..27 are the category names, 0..23 the messages
    wire [4:0] shown = (state == S_MAIN_MENU) ? {3'b110, cat_id} : msg_id;

    reg [6:0] seen;              // {state, shown} one clock ago
    reg       select_prev, sos_prev;
    reg       confirm_d, sos_d;  // delayed so msg_id has already updated

    always @(posedge clk) begin
        if (!rst_n) begin
            seen        <= {S_MAIN_MENU, 5'd24};
            select_prev <= 1'b0;
            sos_prev    <= 1'b0;
            confirm_d   <= 1'b0;
            sos_d       <= 1'b0;
        end else begin
            seen        <= {state, shown};
            select_prev <= btn_select;
            sos_prev    <= btn_sos;
            confirm_d   <= btn_select & ~select_prev & (state == S_MSG_VIEW);
            sos_d       <= btn_sos & ~sos_prev;
        end
    end

    // Entering the message view is silent: the message was just spoken
    wire changed = ({state, shown} != seen) && (state != S_MSG_VIEW);
    wire speak   = !host_mode && (changed || confirm_d || sos_d);

    reg       start;
    reg [4:0] clip;

    always @(posedge clk) begin
        if (!rst_n) begin
            start <= 1'b0;
            clip  <= 5'd0;
        end else begin
            start <= speak;
            if (speak) clip <= shown;
        end
    end

    //-------------------------------------------------------------------------
    // Playback
    //-------------------------------------------------------------------------
    wire [18:0] first, last;

    voice_table u_voice_table (
        .clip  (clip),
        .first (first),
        .last  (last)
    );

    reg [7:0] rom [0:VOICE_BYTES-1];

    initial $readmemh(VOICE_FILE, rom);

    reg [18:0] addr, end_addr;
    reg [15:0] tick_count;
    reg [7:0]  rom_data;

    wire sample_tick = (tick_count == CLKS_PER_SAMPLE - 1);

    always @(posedge clk) rom_data <= rom[addr];

    always @(posedge clk) begin
        if (!rst_n || host_mode) begin
            playing    <= 1'b0;
            addr       <= 19'd0;
            end_addr   <= 19'd0;
            tick_count <= 16'd0;
        end else if (start) begin
            playing    <= 1'b1;
            addr       <= first;
            end_addr   <= last;
            tick_count <= 16'd0;
        end else if (playing) begin
            if (sample_tick) begin
                tick_count <= 16'd0;
                if (addr == end_addr) playing <= 1'b0;
                else                  addr    <= addr + 19'd1;
            end else begin
                tick_count <= tick_count + 16'd1;
            end
        end
    end

    // 8-bit PWM at about 390 kHz; silence is half duty
    reg [7:0] pwm_count;
    reg [7:0] sample;

    always @(posedge clk) begin
        if (!rst_n) begin
            pwm_count <= 8'd0;
            sample    <= 8'd128;
            pwm       <= 1'b0;
        end else begin
            pwm_count <= pwm_count + 8'd1;
            sample    <= playing ? rom_data : 8'd128;
            pwm       <= (pwm_count < sample);
        end
    end

endmodule

`default_nettype wire
