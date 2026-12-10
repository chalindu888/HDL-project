`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// scan_engine
//   Generic single-switch scan engine, protocol v2 §3 (normative).
//
//   Page   : N items (1..255), G groups (0..16). Group g covers items
//            start[g] .. start[g]+len[g]-1. G <= 1 means a flat page.
//   Levels : GROUP (cursor = group index) and ITEM (cursor = item index).
//
//   Groups are staged with SET_GROUP (grp_we) and committed by SET_PAGE
//   (pg_commit). chk_ok is the combinational validation of a SET_PAGE whose
//   N/G are on chk_n/chk_g: N in 1..255, G in 0..16, groups 0..G-1 staged
//   since the last commit, and start+len <= N for each. The decoder only
//   asserts pg_commit when chk_ok was high. A commit clears the staged
//   'defined' bits (the next page must stage its groups again).
//
//   States : SCAN (scanning if a page is valid) and WAIT (WAIT_PAGE).
//
//   Step timing (ticks) : first_item_dwell*10 when the cursor is on the first
//   position of the current level (group 0, item 0 of a flat page, or the
//   group's first item at ITEM level), otherwise scan_period*10.
//   The step timer freezes while the switch is held or while paused.
//
//   scan_period = 0 turns auto-advance off: the cursor then moves only on
//   BTND/BTNU, and max_loops / IDLE never fire (protocol v3).
//
//   Board buttons (§3.2, one-clock pulses on the press edge): BTND/BTNU step
//   the cursor +1/-1 with wrap at the current level and restart the step
//   timer; BTNC acts exactly like a switch short press and BTNL exactly like
//   a switch long press (source 1 on SELECT/BACK); BTNR raises EMERGENCY.
//   BTND/BTNU/BTNC/BTNL are ignored in WAIT_PAGE and PAUSE and with no page;
//   any acting button resets the max_loops count and re-arms IDLE.
//
//   max_loops : a full pass is "level length" scan steps with no press. When
//   max_loops passes complete: at ITEM level of a grouped page, return to
//   GROUP level with the cursor on the current group; at the top level, send
//   IDLE once (until the next press or page) and keep scanning.
//
//   Emergency (very long press or BTNR) works in every state while enabled,
//   including PAUSE and WAIT_PAGE. EMERGENCY_CLEAR (emerg_clear) works in
//   every state. If a clear and a raise arrive on the same clock, the clear
//   is reported first and the raise one clock later (emergency wins).
//
//   enable = host mode. While low the page is dropped and no events are
//   produced except the EMERGENCY(0) of a host clear.
//
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module scan_engine #(
    parameter integer WAIT_TICKS = 300           // 3 s WAIT_PAGE fallback
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        tick,
    input  wire        enable,

    // runtime configuration
    input  wire [8:0]  scan_period,               // 100 ms units, 0 = off
    input  wire [8:0]  dwell,                     // 100 ms units
    input  wire [3:0]  max_loops,                 // 1..9
    input  wire        paused,

    // switch
    input  wire        sw_down,                   // debounced level
    input  wire        ev_down,
    input  wire        ev_short,
    input  wire        ev_long,
    input  wire        ev_vlong,

    // onboard buttons (one-clock press-edge pulses, host mode, §3.2)
    input  wire        btn_next,                  // BTND
    input  wire        btn_prev,                  // BTNU
    input  wire        btn_select,                // BTNC = switch short press
    input  wire        btn_back,                  // BTNL = switch long press
    input  wire        btn_emerg,                 // BTNR

    // host commands
    input  wire        emerg_clear,
    input  wire        grp_we,
    input  wire [3:0]  grp_idx,
    input  wire [7:0]  grp_start,
    input  wire [7:0]  grp_len,
    input  wire [7:0]  chk_n,
    input  wire [7:0]  chk_g,
    output reg         chk_ok,
    input  wire        pg_commit,
    input  wire [7:0]  pg_token,
    input  wire [7:0]  pg_n,
    input  wire [4:0]  pg_g,

    // event pulses (payload valid with the pulse; 'token' is the page token)
    output reg         cursor_ev,
    output reg         cursor_level,              // 0 group, 1 item
    output reg  [7:0]  cursor_idx,
    output reg         select_ev,
    output reg  [7:0]  select_idx,
    output reg         select_src,                // 0 switch, 1 button
    output reg         back_ev,
    output reg         back_src,                  // 0 long press, 1 BTNL
    output reg         emerg_ev,
    output reg         emerg_raised,              // 1 raised, 0 cleared
    output reg  [1:0]  emerg_src,                 // 0 switch, 1 BTNR, 2 host
    output reg         idle_ev,

    // status
    output reg  [7:0]  token,
    output reg         page_valid,
    output wire        wait_page,
    output reg         level,
    output reg  [7:0]  cursor,
    output reg         emerg_latched
);

    localparam S_SCAN = 1'b0,
               S_WAIT = 1'b1;
    localparam L_GROUP = 1'b0,
               L_ITEM  = 1'b1;

    //-------------------------------------------------------------------------
    // Page storage: staged and committed groups, flat vectors (8 bits each)
    //-------------------------------------------------------------------------
    reg [127:0] st_start, st_len;
    reg [15:0]  st_def;
    reg [127:0] c_start,  c_len;
    reg [7:0]   n_items;
    reg [4:0]   n_groups;

    integer i;

    // SET_PAGE validation
    always @* begin
        chk_ok = (chk_n != 8'd0) && (chk_g <= 8'd16);
        for (i = 0; i < 16; i = i + 1) begin
            if (i < chk_g) begin
                if (!st_def[i])
                    chk_ok = 1'b0;
                if ({1'b0, st_start[i*8 +: 8]} + {1'b0, st_len[i*8 +: 8]}
                        > {1'b0, chk_n})
                    chk_ok = 1'b0;
            end
        end
    end

    //-------------------------------------------------------------------------
    // Scan state
    //-------------------------------------------------------------------------
    reg        state;
    reg [3:0]  cur_grp;      // group being scanned at ITEM level
    reg [12:0] timer;        // ticks in the current step (max 4500)
    reg [7:0]  steps;        // steps in the current pass
    reg [3:0]  loops;        // full passes with no press
    reg        idle_sent;
    reg [8:0]  wait_timer;
    reg        ign_press;    // current press started in WAIT/PAUSE/no page
    reg        em_defer;
    reg        em_defer_src;

    assign wait_page = (state == S_WAIT);

    wire flat = (n_groups <= 5'd1);

    // group at the cursor (GROUP level) and the group being scanned (ITEM)
    wire [7:0] cg_start = c_start[cursor[3:0]*8 +: 8];
    wire [7:0] cg_len   = c_len  [cursor[3:0]*8 +: 8];
    wire [7:0] ig_start = c_start[cur_grp*8 +: 8];
    wire [7:0] ig_len   = c_len  [cur_grp*8 +: 8];

    reg [7:0] lvl_lo, lvl_len;
    always @* begin
        if (level == L_GROUP) begin
            lvl_lo  = 8'd0;
            lvl_len = {3'd0, n_groups};
        end else if (flat) begin
            lvl_lo  = 8'd0;
            lvl_len = n_items;
        end else begin
            lvl_lo  = ig_start;
            lvl_len = ig_len;
        end
    end

    wire [7:0] lvl_hi = lvl_lo + lvl_len - 8'd1;

    // x10 = x8 + x2 (period up to 300 -> 3000 ticks, dwell up to 450 -> 4500)
    wire [12:0] period_ticks = {1'b0, scan_period, 3'b000} + {3'b000, scan_period, 1'b0};
    wire [12:0] dwell_ticks  = {1'b0, dwell, 3'b000} + {3'b000, dwell, 1'b0};
    wire [12:0] step_len     = (cursor == lvl_lo) ? dwell_ticks : period_ticks;
    wire        auto_on      = (scan_period != 9'd0);

    // manual step targets (wrap inside the current level)
    wire [7:0] cur_next = (cursor >= lvl_hi) ? lvl_lo : cursor + 8'd1;
    wire [7:0] cur_prev = (cursor <= lvl_lo) ? lvl_hi : cursor - 8'd1;

    // emergency raise request this clock
    wire em_req = enable & (ev_vlong | btn_emerg | em_defer);
    wire em_src = em_defer ? em_defer_src : (ev_vlong ? 1'b0 : 1'b1);

    // press qualifiers
    wire press_ok = (state == S_SCAN) & page_valid & ~ign_press & ~paused;

    // board buttons act only while scanning a page, not paused (§3.2)
    wire btn_ok   = (state == S_SCAN) & page_valid & ~paused & enable;
    wire btn_any  = btn_next | btn_prev | btn_select | btn_back;

    // BTNC is exactly a short press, BTNL exactly a long press
    wire sw_short  = ev_short & press_ok;
    wire sw_long   = ev_long  & press_ok;
    wire do_short  = sw_short | (btn_select & btn_ok);
    wire do_long   = sw_long  | (btn_back   & btn_ok);
    wire do_step   = (btn_next | btn_prev) & btn_ok;
    wire act_src   = ~(sw_short | sw_long);      // 0 switch, 1 board button

    always @(posedge clk) begin
        if (!rst_n) begin
            st_start      <= 128'd0;
            st_len        <= 128'd0;
            st_def        <= 16'd0;
            c_start       <= 128'd0;
            c_len         <= 128'd0;
            n_items       <= 8'd0;
            n_groups      <= 5'd0;
            token         <= 8'd0;
            page_valid    <= 1'b0;
            state         <= S_SCAN;
            level         <= L_ITEM;
            cursor        <= 8'd0;
            cur_grp       <= 4'd0;
            timer         <= 13'd0;
            steps         <= 8'd0;
            loops         <= 4'd0;
            idle_sent     <= 1'b0;
            wait_timer    <= 9'd0;
            ign_press     <= 1'b0;
            em_defer      <= 1'b0;
            em_defer_src  <= 1'b0;
            emerg_latched <= 1'b0;
            cursor_ev     <= 1'b0;
            cursor_level  <= 1'b0;
            cursor_idx    <= 8'd0;
            select_ev     <= 1'b0;
            select_idx    <= 8'd0;
            select_src    <= 1'b0;
            back_ev       <= 1'b0;
            back_src      <= 1'b0;
            emerg_ev      <= 1'b0;
            emerg_raised  <= 1'b0;
            emerg_src     <= 2'd0;
            idle_ev       <= 1'b0;
        end else begin
            cursor_ev <= 1'b0;
            select_ev <= 1'b0;
            back_ev   <= 1'b0;
            emerg_ev  <= 1'b0;
            idle_ev   <= 1'b0;
            em_defer  <= 1'b0;

            // staging
            if (grp_we) begin
                st_start[grp_idx*8 +: 8] <= grp_start;
                st_len  [grp_idx*8 +: 8] <= grp_len;
                st_def  [grp_idx]        <= 1'b1;
            end

            // a press that starts while it cannot act is ignored to release
            if (ev_down)
                ign_press <= (state == S_WAIT) | paused | ~page_valid | ~enable;

            // a board button that can act restarts the max_loops count
            if (btn_any && btn_ok) begin
                steps     <= 8'd0;
                loops     <= 4'd0;
                idle_sent <= 1'b0;
            end

            // a new press that can act restarts the max_loops count
            // (press_ok would still use the previous press's ign_press)
            if (ev_down && state == S_SCAN && page_valid && !paused && enable) begin
                steps     <= 8'd0;
                loops     <= 4'd0;
                idle_sent <= 1'b0;
            end

            //-----------------------------------------------------------------
            // Main behaviour
            //-----------------------------------------------------------------
            if (pg_commit) begin
                c_start      <= st_start;
                c_len        <= st_len;
                st_def       <= 16'd0;
                n_items      <= pg_n;
                n_groups     <= pg_g;
                token        <= pg_token;
                page_valid   <= 1'b1;
                state        <= S_SCAN;
                level        <= (pg_g >= 5'd2) ? L_GROUP : L_ITEM;
                cursor       <= 8'd0;
                cur_grp      <= 4'd0;
                timer        <= 13'd0;
                steps        <= 8'd0;
                loops        <= 4'd0;
                idle_sent    <= 1'b0;
                cursor_ev    <= 1'b1;
                cursor_level <= (pg_g >= 5'd2) ? L_GROUP : L_ITEM;
                cursor_idx   <= 8'd0;
                // a press in progress belonged to the old page
                if (sw_down) ign_press <= 1'b1;
            end else if (!enable) begin
                page_valid <= 1'b0;
                state      <= S_SCAN;
                timer      <= 13'd0;
                wait_timer <= 9'd0;
            end else if (state == S_WAIT) begin
                if (tick) begin
                    if (wait_timer == WAIT_TICKS - 1) begin
                        // no page arrived: resume the old page from the start
                        wait_timer <= 9'd0;
                        state      <= S_SCAN;
                        if (page_valid) begin
                            level        <= flat ? L_ITEM : L_GROUP;
                            cursor       <= 8'd0;
                            cur_grp      <= 4'd0;
                            timer        <= 13'd0;
                            steps        <= 8'd0;
                            loops        <= 4'd0;
                            cursor_ev    <= 1'b1;
                            cursor_level <= flat ? L_ITEM : L_GROUP;
                            cursor_idx   <= 8'd0;
                        end
                    end else begin
                        wait_timer <= wait_timer + 9'd1;
                    end
                end
            end else if (page_valid) begin
                if (do_short) begin
                    if (level == L_GROUP) begin
                        if (cg_len == 8'd1) begin
                            select_ev  <= 1'b1;
                            select_idx <= cg_start;
                            select_src <= act_src;
                            state      <= S_WAIT;
                            wait_timer <= 9'd0;
                        end else begin
                            level        <= L_ITEM;
                            cur_grp      <= cursor[3:0];
                            cursor       <= cg_start;
                            timer        <= 13'd0;
                            steps        <= 8'd0;
                            loops        <= 4'd0;
                            cursor_ev    <= 1'b1;
                            cursor_level <= L_ITEM;
                            cursor_idx   <= cg_start;
                        end
                    end else begin
                        select_ev  <= 1'b1;
                        select_idx <= cursor;
                        select_src <= act_src;
                        state      <= S_WAIT;
                        wait_timer <= 9'd0;
                    end
                end else if (do_long) begin
                    if (level == L_ITEM && !flat) begin
                        level        <= L_GROUP;
                        cursor       <= {4'd0, cur_grp};
                        timer        <= 13'd0;
                        steps        <= 8'd0;
                        loops        <= 4'd0;
                        cursor_ev    <= 1'b1;
                        cursor_level <= L_GROUP;
                        cursor_idx   <= {4'd0, cur_grp};
                    end else begin
                        back_ev    <= 1'b1;
                        back_src   <= act_src;
                        state      <= S_WAIT;
                        wait_timer <= 9'd0;
                    end
                end else if (do_step) begin
                    // BTND / BTNU: manual step, restart the step timer
                    cursor       <= btn_next ? cur_next : cur_prev;
                    timer        <= 13'd0;
                    cursor_ev    <= 1'b1;
                    cursor_level <= level;
                    cursor_idx   <= btn_next ? cur_next : cur_prev;
                end else if (tick && auto_on && !sw_down && !paused) begin
                    if (timer + 13'd1 >= step_len) begin
                        timer <= 13'd0;
                        if (steps + 8'd1 >= lvl_len && loops + 4'd1 >= max_loops
                                && level == L_ITEM && !flat) begin
                            // max_loops at ITEM level: back to GROUP level
                            steps        <= 8'd0;
                            loops        <= 4'd0;
                            level        <= L_GROUP;
                            cursor       <= {4'd0, cur_grp};
                            cursor_ev    <= 1'b1;
                            cursor_level <= L_GROUP;
                            cursor_idx   <= {4'd0, cur_grp};
                        end else begin
                            if (steps + 8'd1 >= lvl_len) begin
                                steps <= 8'd0;
                                if (loops + 4'd1 >= max_loops) begin
                                    loops <= 4'd0;
                                    if (!idle_sent) begin
                                        idle_ev   <= 1'b1;
                                        idle_sent <= 1'b1;
                                    end
                                end else begin
                                    loops <= loops + 4'd1;
                                end
                            end else begin
                                steps <= steps + 8'd1;
                            end
                            // normal step with wrap-around
                            cursor       <= cur_next;
                            cursor_ev    <= 1'b1;
                            cursor_level <= level;
                            cursor_idx   <= cur_next;
                        end
                    end else begin
                        timer <= timer + 13'd1;
                    end
                end
            end

            //-----------------------------------------------------------------
            // Emergency: last, so it overrides the state chosen above
            //-----------------------------------------------------------------
            if (emerg_clear) begin
                emerg_latched <= 1'b0;
                emerg_ev      <= 1'b1;
                emerg_raised  <= 1'b0;
                emerg_src     <= 2'd2;
                if (em_req) begin
                    em_defer     <= 1'b1;          // report the raise next clock
                    em_defer_src <= em_src;
                end
            end else if (em_req) begin
                emerg_latched <= 1'b1;
                emerg_ev      <= 1'b1;
                emerg_raised  <= 1'b1;
                emerg_src     <= {1'b0, em_src};
                state         <= S_WAIT;
                wait_timer    <= 9'd0;
            end
        end
    end

endmodule

`default_nettype wire
