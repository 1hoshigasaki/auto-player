package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * Small typed protocol, the same as in the 1.20.1 bridge. No free-form game commands or chat.
 * One difference: names in 1.7.10 have capitals and a damage number, like gregtech:gt.metaitem.01:11308.
 */
public final class Command {
    /** A damage of 32767 means any in recipes. It is never a thing to hold, so it is refused here. */
    static final Pattern ID = Pattern.compile("[A-Za-z0-9_.|+-]+:[A-Za-z0-9_/.|+~ -]+(:[0-9]{1,5})?");
    private static final Map<String,Set<String>> FIELDS = new HashMap<>();
    private static final Set<String> SIDES = set("north","south","east","west","up","down");
    private static final Set<String> FROM_ZERO = set("circuit","toggle","fill","drain","claim");

    /** Quests have no name of the usual form. */
    private static final Pattern QUEST = Pattern.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}");

    /** Names of planets, creatures and augments. */
    private static final Pattern NOTE = Pattern.compile("[A-Za-z0-9_.' -]{1,40}");
    /** Ways to do it. The first is the usual one. */
    private static List<String> kinds(String action) {
        switch (action) {
            case "dark": return Arrays.asList("state","on","off");
            case "augment": return Arrays.asList("press","on","off");
            case "charge": return Arrays.asList("bag","wear");
            case "use": return Arrays.asList("plain","sneak");
            case "fight": return Arrays.asList("chase","stay");
            default: return Arrays.asList("floor","roof");
        }
    }
    /** Blocks of one pattern, and how far from its origin. */
    static final int CELLS = 256, SPAN = 32;
    /** Longest time to hold the use button. */
    static final int HELD = 1200;
    /** Longest fight, ten minutes. */
    static final int BOUT = 12000;

    static Set<String> set(String... names) { return new HashSet<>(Arrays.asList(names)); }
    private static void add(String actions,String... fields) {
        Set<String> all = set(fields);
        all.add("action");
        all.add("session");
        for (String action : actions.split(" ")) FIELDS.put(action,all);
    }
    static {
        FIELDS.put("stop",set("action"));
        add("survey bucket lava gate claim loadout prospect yard seal");
        add("scout trek anchor","x","z");
        add("walk return maintain probe dig shaft tunnel dive cast ignite","x","y","z");
        add("plot","count");
        add("census");
        add("climb","y");
        add("platform gaps circuit grove toggle harvest","x","y","z","count");
        add("connect shutter face uncover output_items output_fluids inspect","x","y","z","side");
        add("drift","x","y","z","side","count");  // New here: a straight tunnel of 3 by 3.
        add("well","block","x","z");
        add("mine scoop","block","count");
        add("craft","recipe");
        add("ae_cancel ae_place ae_remove ae_card","x","y","z","side","item");
        add("ae_filter","x","y","z","side","item","count");
        add("ae_setting","x","y","z","side","setting");
        add("ae_tunnel ae_nodes","x","y","z","side","count");
        add("ae_pattern","x","y","z","side","recipe","count");
        add("ae_forget","x","y","z","side","recipe","product");
        add("equip build","item");
        add("place","item","x","y","z");
        add("fill drain unbuild cover ae_info pour","x","y","z","side","item");
        add("purge","item","slot");
        add("discard trash","item","count");
        add("submit","quest");
        add("eat menu");
        add("cook loot","count");
        add("bee_bag");
        add("bee_scan","slot");
        add("bee_read bee_scoop bee_take","x","y","z");
        add("bee_put","x","y","z","slot");
        add("bee_fetch","x","y","z","count");
        add("bonsai","x","y","z","side","count");
        // Armor, space and magic.
        add("vitals land unload board");
        add("wear doff use","item");
        add("launch refuel pedestal","x","y","z");
        add("charge toss","x","y","z","item");
        add("modify strip","x","y","z","item","parts");
        add("tinker","x","y","z","item","parts");
        add("augment","name");
        add("fight","count");
        add("dark","kind");
        add("pattern compare","x","y","z","blocks");
        add("insert extract ae_store ae_take ae_request","x","y","z","side","item","count");
    }
    /** Fields that an action may have on top. */
    private static Set<String> extra(String action) {
        switch (action) {
            case "platform": case "gaps": return set("side","depth","item","kind");  // All but side are new here.
            case "place": case "bee_put": return set("side");
            case "craft": case "pour": return set("count");
            case "harvest": case "eat": case "loot": case "bonsai": return set("item");
            case "cook": return set("item","x","y","z");  // The place of a chest.
            case "menu": case "vitals": return set("x","y","z");
            case "census": return set("x","y","z","range");
            case "launch": return set("item","planet");
            case "refuel": case "pedestal": return set("item");
            case "charge": case "augment": return set("kind");
            case "toss": return set("count");
            case "use": return set("x","y","z","side","creature","count","ticks","kind");
            case "claim": return set("quest","pick");
            case "fight": return set("item","creature","ticks","kind");
            case "fill": case "drain": return set("slot");
            case "ae_pattern": return set("product");
            default: return Collections.emptySet();
        }
    }

    public final String action, session, block, side;
    public final int x, y, z, count;
    /** For an area its size from north to south, for use the ticks to hold the button. 0 when it was not given. */
    public final int depth;
    /** One of kinds, for an area whether it is a floor or a roof. */
    public final String kind;
    /** Planet, creature or augment, or empty. */
    public final String note;
    /** The blocks of a pattern. They stay on the client. */
    final List<Cell> cells;
    /** Whether a place was given at all. */
    public final boolean placed;

    /** One block of a pattern. Without a damage number any is right. */
    static final class Cell {
        final String id;
        final int x, y, z;
        Cell(String id,int x,int y,int z) { this.id = id; this.x = x; this.y = y; this.z = z; }
    }

    public Command(String action,String session,int x,int y,int z,String block,int count,String side) { this(action,session,x,y,z,block,count,side,0,kinds(action).get(0)); }
    Command(String action,String session,int x,int y,int z,String block,int count,String side,int depth,String kind) { this(action,session,x,y,z,block,count,side,depth,kind,"",false,Collections.<Cell>emptyList()); }
    /** As it arrives at the server. */
    public Command(String action,int x,int y,int z,String block,int count,String side,int depth,String kind,String note,boolean placed) { this(action,"",x,y,z,block,count,side,depth,kind,note,placed,Collections.<Cell>emptyList()); }
    private Command(String action,String session,int x,int y,int z,String block,int count,String side,int depth,String kind,String note,boolean placed,List<Cell> cells) {
        this.note = note;
        this.placed = placed;
        this.cells = cells;
        this.depth = depth;
        this.kind = kind;
        this.action = action;
        this.session = session;
        this.x = x;
        this.y = y;
        this.z = z;
        this.block = block;
        this.count = count;
        this.side = side;
    }
    /** A step that an errand asks the server for, at the same place. */
    Command step(String action) { return new Command(action,session,x,y,z,block,least(action),side,depth,kind,note,placed,Collections.<Cell>emptyList()); }
    /** Several names in one text. */
    private static boolean composed(String action) { return GridWords.composed(action) || action.equals("modify") || action.equals("strip") || action.equals("tinker"); }
    /** Zero means no circuit, or any container of the kind. The client and the server share this rule. */
    static int least(String action) { return FROM_ZERO.contains(action) ? 0 : GridWords.least(action); }
    /** The server checks again what arrives over the network. */
    public boolean sound() {
        return FIELDS.containsKey(action) && count>=least(action) && count<=GridWords.most(action) && SIDES.contains(side)
                && depth>=0 && depth<=(action.equals("use") ? HELD : action.equals("fight") ? BOUT : 64) && kinds(action).contains(kind) && (note.isEmpty() || NOTE.matcher(note).matches())
                && (block.isEmpty() || (composed(action) ? GridWords.sound(block) : named(block))) && Math.abs(x)<=29999984 && Math.abs(z)<=29999984 && Math.abs(y)<=2048;
    }
    static boolean named(String id) {
        if (id.length()>200 || !ID.matcher(id).matches()) return false;
        int first = id.indexOf(':'), last = id.lastIndexOf(':');
        return first==last || Integer.parseInt(id.substring(last+1))<32767;
    }

    public static Command parse(String body) {
        Object root = Json.parse(body);
        if (!(root instanceof Map)) throw new IllegalArgumentException("Expected a JSON object");
        Map<?,?> obj = (Map<?,?>) root;
        String action = string(obj,"action");
        Set<String> fields = FIELDS.get(action);
        if (fields==null) throw new IllegalArgumentException("Unknown action");
        fields = new HashSet<>(fields);
        for (String extra : extra(action)) if (obj.containsKey(extra)) fields.add(extra);
        if (!fields.equals(obj.keySet())) throw new IllegalArgumentException("Incorrect command fields");
        if (action.equals("stop")) return new Command(action,"",0,0,0,"",1,"up");
        if (set("cook","menu","vitals","use","census").contains(action)) Go.check(obj.containsKey("x")==obj.containsKey("z") && obj.containsKey("x")==obj.containsKey("y"),"Give the whole place");
        String session = string(obj,"session"), id = "";
        if (obj.containsKey("quest")) {
            id = string(obj,"quest");
            Go.check(QUEST.matcher(id).matches(),"Use the ID of the quest from claim");
        }
        for (String key : new String[]{"recipe","item","block","setting"}) if (obj.containsKey(key)) {
            id = string(obj,key);
            if (!named(id)) throw new IllegalArgumentException("Use an ID like minecraft:log or gregtech:gt.metaitem.01:11308");
        }
        if (obj.containsKey("product")) {
            id += "|"+string(obj,"product");
            if (!GridWords.sound(id)) throw new IllegalArgumentException("Use an ID like minecraft:log or gregtech:gt.metaitem.01:11308");
        }
        if (obj.containsKey("parts")) {
            Go.check(obj.get("parts") instanceof List,"Give a list of parts");
            for (Object part : (List<?>) obj.get("parts")) id += "|"+part;
            if (!GridWords.sound(id)) throw new IllegalArgumentException("Give up to 21 parts by ID, like gregtech:gt.metaitem.01:11308");
        }
        String note = "";
        for (String key : new String[]{"planet","creature","name"}) if (obj.containsKey(key)) {
            note = string(obj,key);
            Go.check(NOTE.matcher(note).matches(),"Invalid "+key);
        }
        String side = obj.containsKey("side") ? string(obj,"side") : "up";
        if (!SIDES.contains(side)) throw new IllegalArgumentException("Invalid block face");
        String kind = obj.containsKey("kind") ? string(obj,"kind") : kinds(action).get(0);
        Go.check(kinds(action).contains(kind),"Choose "+String.join(" or ",kinds(action)));
        Go.check(!action.equals("use") || !obj.containsKey("creature") || !obj.containsKey("x"),"Choose a block or a creature");
        int most = 29999984;
        // A slot or a pick counts from 0, and 0 means none here.
        int count = obj.containsKey("slot") ? number(obj,"slot",0,35)+1 : obj.containsKey("pick") ? number(obj,"pick",0,62)+1
                : action.equals("census") ? obj.containsKey("range") ? number(obj,"range",Tally.LEAST,Tally.MOST) : Tally.RANGE
                : obj.containsKey("count") ? number(obj,"count",least(action),action.equals("circuit") ? 24 : GridWords.most(action)) : least(action);
        return new Command(action,session,obj.containsKey("x") ? number(obj,"x",-most,most) : 0,
                obj.containsKey("y") ? number(obj,"y",-2048,2048) : 0,
                obj.containsKey("z") ? number(obj,"z",-most,most) : 0,id,count,side,
                obj.containsKey("depth") ? number(obj,"depth",1,64) : obj.containsKey("ticks") ? number(obj,"ticks",1,action.equals("fight") ? BOUT : HELD) : 0,kind,
                note,obj.containsKey("x"),obj.containsKey("blocks") ? cells(obj.get("blocks")) : Collections.<Cell>emptyList());
    }
    /** A list like [["minecraft:stone",0,0,0],...]. */
    private static List<Cell> cells(Object given) {
        String form = "Give up to "+CELLS+" blocks like [\"minecraft:stone\",0,0,0], at most "+SPAN+" from the origin";
        Go.check(given instanceof List && !((List<?>) given).isEmpty() && ((List<?>) given).size()<=CELLS,form);
        List<Cell> all = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (Object row : (List<?>) given) {
            Go.check(row instanceof List && ((List<?>) row).size()==4,form);
            List<?> r = (List<?>) row;
            Go.check(r.get(0) instanceof String && named((String) r.get(0)),form);
            int[] at = new int[3];
            for (int i=0;i<3;i++) {
                Go.check(r.get(i+1) instanceof Json.Num && r.get(i+1).toString().matches("-?[0-9]{1,2}"),form);
                at[i] = Integer.parseInt(r.get(i+1).toString());
                Go.check(Math.abs(at[i])<=SPAN,form);
            }
            Go.check(seen.add(at[0]+"/"+at[1]+"/"+at[2]),"Two blocks at "+at[0]+" / "+at[1]+" / "+at[2]);
            all.add(new Cell((String) r.get(0),at[0],at[1],at[2]));
        }
        return all;
    }
    private static String string(Map<?,?> o,String key) {
        if (o.get(key) instanceof String) return (String) o.get(key);
        throw new IllegalArgumentException("Missing or invalid "+key);
    }
    private static int number(Map<?,?> o,String key,int min,int max) {
        Object value = o.get(key);
        if (value instanceof Json.Num && value.toString().matches("-?[0-9]{1,9}")) {
            int n = Integer.parseInt(value.toString());
            if (n>=min && n<=max) return n;
        }
        throw new IllegalArgumentException("Invalid "+key+" ("+min+" to "+max+")");
    }
}
