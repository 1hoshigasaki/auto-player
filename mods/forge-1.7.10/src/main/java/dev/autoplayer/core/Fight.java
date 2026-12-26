package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

/**
 * Fights with real clicks: walks up to a creature or waits for it, hits it or shoots, and leaves before it gets dangerous.
 * Without a name it takes on every normal monster near it. Something with far more health, such as a boss or an infernal mob, has to be named.
 */
public final class Fight implements Errand {
    public static final class Foe {
        public final int id;
        public final String name;
        /** Blocks between it and the eye, health now and at most. */
        public final double gap, health, most;
        /** Nothing is in the way. */
        public final boolean seen;
        /** A creeper that is about to blow up. */
        public final boolean fuse;
        public Foe(int id,String name,double gap,double health,double most,boolean seen,boolean fuse) {
            this.id = id; this.name = name; this.gap = gap; this.health = health; this.most = most; this.seen = seen; this.fuse = fuse;
        }
    }
    public interface Arena {
        /** Monsters in this range, the nearest first. Never a player. With a name only creatures of this name, also peaceful ones. */
        List<Foe> foes(String name,double range);
        double health();
        double most();
        /** This item, or with an empty name the best weapon in the bag. False when there is none. */
        boolean arm(String item);
        /** The thing in the hand shoots. */
        boolean ranged();
        /** One tick of drawing, loading or shooting at it. */
        void shoot(Foe foe);
        void hit(Foe foe);
        void face(Foe foe);
        /** One tick towards it or away from it. Stands still where the ground is missing or burns. */
        void step(Foe foe,boolean away);
        void still();
    }
    /** Three blocks are the reach of a sword. Half a second passes before a creature can be hurt again. */
    static final double REACH = 3, NEAR = 16, STRONG = 60;
    static final int PAUSE = 10, QUIET = 60, STUCK = 600;
    /** These only fight back. Hitting one calls all of its friends. */
    static final Set<String> CALM = Command.set("PigZombie","Enderman");

    private final Arena arena;
    private final String name, weapon;
    private final int goal, time;
    private final boolean stay;
    private final double leave;
    private final Map<String,Integer> down = new TreeMap<>();
    private final List<Integer> before = new ArrayList<>();
    private final double start;
    private int ticks, rest, quiet, idle, target = -1;
    private String aimed = "";
    private double last;

    public Fight(Arena arena,Command c) {
        this.arena = arena;
        name = c.note;
        weapon = c.block;
        goal = c.count;
        time = c.depth>0 ? c.depth : 1200;
        stay = c.kind.equals("stay");
        // A named fight was planned, so it may go a little deeper than a surprise.
        leave = Math.max(8,arena.most()*(name.isEmpty() ? .5 : .4));
        start = arena.health();
        Go.check(arena.arm(weapon),weapon.isEmpty() ? "No weapon in the bag" : "Missing "+weapon);
        Go.check(start>leave,"Too little health to fight. Eat first");
    }
    /** Worth hitting without being asked. */
    public static boolean fair(Foe f) { return f.most<=STRONG && !CALM.contains(kind(f.name)); }
    private static String kind(String name) { return name.substring(name.lastIndexOf('.')+1); }

    /** The nearest one to hit back at while the bot does something else, or null. */
    public static Foe threat(Arena arena) {
        for (Foe f : arena.foes("",REACH+.5)) if (f.seen && fair(f)) return f;
        return null;
    }
    @Override public void end() { arena.still(); }
    @Override public Map<String,Object> tick() {
        ticks++;
        if (rest>0) rest--;
        List<Foe> all = arena.foes(name,NEAR);
        if (name.isEmpty()) { all = new ArrayList<>(all); all.removeIf(f -> !fair(f)); }
        Foe same = null;
        for (Foe f : all) if (f.id==target) same = f;
        // Gone from sight while it was nearly dead, or dead: it counts when we had hit it.
        if (target>=0 && (same==null || same.health<=0)) {
            if (last<=0 || same!=null || before.contains(target)) down.merge(aimed,1,Integer::sum);
            before.remove((Integer) target);
            target = -1;
        }
        int won = 0;
        for (int n : down.values()) won += n;
        if (won>=goal) return report("");
        if (arena.health()<=leave) return report("Left at "+Math.round(arena.health())+" health. Get away, eat, then go on");
        if (ticks>=time) return report("Time is up");
        Foe foe = null;
        for (Foe f : all) if (f.health>0 && (foe==null || f.id==target && !foe.fuse || f.fuse && f.gap<4)) foe = f;
        if (foe==null) {
            arena.still();
            return ++quiet>=QUIET && !stay ? report(won==0 && ticks<=QUIET+1 ? "Nothing to fight within "+(int) NEAR+" blocks" : "Nothing left") : null;
        }
        quiet = 0;
        Go.check(arena.arm(weapon),"The weapon broke or is gone");
        arena.face(foe);
        if (foe.id!=target) idle = 0;
        target = foe.id;
        aimed = foe.name;
        last = foe.health;
        if (arena.ranged()) {
            // Nobody shoots at something that already bites. A step back is all there is room for.
            if (foe.gap<REACH && !stay) arena.step(foe,true); else arena.still();
            if (foe.seen) { arena.shoot(foe); if (!before.contains(foe.id)) before.add(foe.id); }
            return stuck(foe.seen);
        }
        if (foe.fuse && foe.gap<4 && rest>0 && !stay) { arena.step(foe,true); return null; }
        if (foe.gap<=REACH && foe.seen) {
            arena.still();
            if (rest==0) { arena.hit(foe); rest = PAUSE; if (!before.contains(foe.id)) before.add(foe.id); }
            return stuck(true);
        }
        if (stay) arena.still(); else arena.step(foe,false);
        return stuck(false);
    }
    private Map<String,Object> stuck(boolean busy) {
        idle = busy || stay ? 0 : idle+1;
        return idle>=STUCK ? report("Cannot get to "+aimed) : null;
    }
    private Map<String,Object> report(String why) {
        arena.still();
        Map<String,Object> row = Flight.row("down",down,"lost",Math.max(0,Math.round(start-arena.health())),"health",Math.round(arena.health()),"seconds",ticks/20,"near",rows(arena.foes("",NEAR)));
        if (!why.isEmpty()) row.put("note",why);
        return row;
    }
    /** For the snapshot and the report. At most eight. */
    public static List<Object> rows(List<Foe> foes) {
        if (foes.isEmpty()) return Collections.emptyList();
        List<Object> all = new ArrayList<>();
        for (Foe f : foes) if (all.size()<8) all.add(Flight.row("name",f.name,"gap",Math.round(f.gap),"health",Math.round(f.health),"seen",f.seen,"strong",f.most>STRONG));
        return all;
    }
}
