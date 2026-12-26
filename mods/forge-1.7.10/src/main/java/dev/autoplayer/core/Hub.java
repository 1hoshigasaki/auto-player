package dev.autoplayer.core;

import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/**
 * Everything between the HTTP server and the game: sessions, refusals, receipts and the snapshot. Runs on the game thread.
 * The names in the snapshot are those of the 1.20.1 bridge.
 */
public final class Hub {
    /** The game behind it. */
    public interface Game {
        /** Changes with the world, the player or the dimension. Null when no private world is open. */
        Object place();
        /** Empty when the player may act, otherwise the reason to wait. */
        String hold();
        World world();
        Body body();
        /** Extra facts for the snapshot, such as pos, items and health. */
        void describe(Map<String,Object> state);
        /** Read-only questions that need the game. Null when this game has no answer. Throws IllegalArgumentException with a reason. */
        Map<String,Object> read(Command command);
        /** Asks the server to count. The answer goes to the bridge, not into a receipt. */
        default void census(Command command) {}
        /** Hands a command to the workshop on the server. */
        void submit(Command command);
        /** Its answer once, with action, ok and data or error. */
        Map<String,Object> result();
        boolean busy();
        void cancel();
        /** Commands that submit knows. */
        Set<String> workshop();
        List<String> features();
        /** The work in hand goes on whatever hold says, because it ends the danger or cannot be left. */
        default boolean tough() { return false; }
        /** Hits back at a monster that is right here. True while it does, and then the work waits. */
        default boolean guard() { return false; }
    }
    private static final Set<String> READS = Command.set("probe","plot","survey","yard","well","gaps","gate","grove","compare","dark");
    /** Reasons to wait that food can help with. */
    private static final Set<String> HUNGRY = Command.set("Starving","Low health");
    /** Reasons that leave nothing to do but wait. */
    private static final Set<String> BLIND = Command.set("Open a private world","Waiting for respawn","Game paused","Close the in-game menu");
    /** In a rocket or a lander. */
    public static final String FLYING = "In flight";
    private static final Set<String> RESCUE = Command.set("vitals","board","wear","doff"), ABOARD = Command.set("vitals","launch","land");
    private final BridgeServer server;
    private final Game game;
    private final Deque<Map<String,Object>> events = new ArrayDeque<>();
    private final Pilot pilot = new Pilot(this::note);
    private Object place;
    private String session = "";
    private Map<String,Object> receipt = new LinkedHashMap<>();
    private long tick, settled = -100;
    private boolean dirty = true, halt;

    public Hub(BridgeServer server,Game game) {
        this.server = server;
        this.game = game;
        note("Bridge started");
    }
    public void note(String text) {
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("time",System.currentTimeMillis());
        row.put("text",text);
        events.addFirst(row);
        if (events.size()>40) events.removeLast();
        dirty = true;
    }
    /** The stop key. */
    public void halt() { halt = true; }
    public String session() { return session; }

    private Map<String,Object> answer(Command c) {
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("action",c.action);
        row.put("time",System.currentTimeMillis());
        try {
            Map<String,Object> data;
            if (c.action.equals("probe")) data = Shaft.probe(game.world(),c.x,c.y,c.z);
            else if (c.action.equals("plot")) {
                int[] at = Go.cell(game.world(),game.body());
                data = Terrain.plot(game.world(),at[0],at[1],at[2],c.count);
            } else if (c.action.equals("compare")) data = Blueprint.compare(game.world(),c);
            else if (c.action.equals("gaps")) data = Floor.of(game.world(),c).report();
            else if (c.action.equals("grove")) data = Grove.look(game.world(),c.x,c.y,c.z,c.count);
            else if (c.action.equals("gate")) {
                int[] at = Go.cell(game.world(),game.body());
                data = Grove.gate(game.world(),at[0],at[1],at[2]);
            } else data = game.read(c);
            Go.check(data!=null,"This bridge cannot do "+c.action+" yet");
            row.put("ok",true);
            row.put("data",data);
        } catch (IllegalArgumentException why) {
            row.put("ok",false);
            row.put("error",why.getMessage());
        }
        return row;
    }

    /** Once every client tick. */
    public void tick() {
        tick++;
        Object now = game.place();
        if (now==null ? place!=null : !now.equals(place)) {
            pilot.stop("World, player or dimension changed",false);
            server.discard();
            game.cancel();
            receipt = new LinkedHashMap<>();
            place = now;
            session = now==null ? "" : UUID.randomUUID().toString();
            note(now==null ? "Left private world" : "Entered a private world");
        }
        Command look = server.look();
        if (look!=null) {
            String no = place==null ? "Open a private world" : look.session.equals(session) ? "" : "Stale session";
            if (no.isEmpty()) game.census(look);
            else server.census(Json.write(GridJobs.row("time",System.currentTimeMillis(),"ok",false,"error",no)));
        }
        Command cmd = server.poll();
        Map<String,Object> result = game.result();
        if (result!=null) {
            receipt = result;
            settled = tick;
            note(result.get("action")+(result.get("error")!=null ? " refused · "+result.get("error") : " completed"));
        }
        String reason = place==null ? "Open a private world" : game.hold();
        if (reason.isEmpty() && pilot.saving()) reason = "Low air";
        if (halt || cmd!=null && cmd.action.equals("stop")) {
            game.cancel();
            if (place!=null) session = UUID.randomUUID().toString();
            pilot.stop(halt ? "Emergency stop" : "Stop requested",true);
            halt = false;
        } else {
            // Hitting back comes first, also at low health. What the bot was doing goes on after it.
            boolean guard = place!=null && !BLIND.contains(reason) && !reason.equals(FLYING) && !pilot.saving() && game.guard();
            if (!reason.isEmpty() && !pilot.saving() && !(pilot.eating() && HUNGRY.contains(reason))) { pilot.stop(reason,false); if (!game.tough()) game.cancel(); }
            else if (place!=null && !guard) pilot.tick(game.world(),game.body());
            if (cmd!=null) take(cmd,reason);
        }
        if (dirty || tick%5==0 || tick-settled<6) {
            publish(reason);
            dirty = false;
        }
    }
    /** Worth doing in any danger. */
    public static boolean rescue(String action) { return RESCUE.contains(action); }
    /** What helps against the reason to wait. */
    private static boolean helps(String action,String reason) {
        return reason.isEmpty() || action.equals("eat") && HUNGRY.contains(reason) || reason.equals(FLYING) && ABOARD.contains(action)
                || !reason.equals(FLYING) && !BLIND.contains(reason) && RESCUE.contains(action);
    }
    private void take(Command cmd,String reason) {
        if (!helps(cmd.action,reason)) note("Rejected · "+reason);
        else if (!cmd.session.equals(session)) note("Rejected · stale session");
        else if (pilot.active() || game.busy()) note("Rejected · stop the current task first");
        else if (READS.contains(cmd.action)) {
            receipt = answer(cmd);
            settled = tick;
            note("Checked "+cmd.action);
        } else if (Pilot.ACTIONS.contains(cmd.action)) {
            try { pilot.begin(cmd,game.world(),game.body()); }
            catch (IllegalArgumentException why) { note("Rejected · "+why.getMessage()); }
        } else if (game.workshop().contains(cmd.action)) {
            game.submit(cmd);
            note("Started "+cmd.action+" "+cmd.block);
        } else note("Rejected · This bridge cannot do "+cmd.action+" yet");
    }

    private void publish(String reason) {
        Map<String,Object> s = new LinkedHashMap<>();
        s.put("time",System.currentTimeMillis());
        s.put("status",place==null ? "waiting" : reason.isEmpty() ? "ready" : "hold");
        s.put("reason",reason);
        s.put("session",session);
        s.put("minecraft","1.7.10");
        s.put("features",features());
        s.put("tick",tick);
        s.put("events",events);
        s.put("busy",game.busy());
        s.put("result",receipt);
        s.put("baritone",pilot.status());
        s.put("world","");
        s.put("remote",false);
        s.put("dimension","");
        game.describe(s);
        server.publish(s);
    }
    private List<String> features() {
        List<String> all = new java.util.ArrayList<>(Arrays.asList("longmine","shaft","tunnel","patient","single","climb","trek","ticks","drift","damage",
                "platform","raised","soil","bridge","area","roof","grove","harvest","dive","scoop","seal","bonsai","eat","meals","pattern"));
        all.addAll(game.features());
        return all;
    }
}
