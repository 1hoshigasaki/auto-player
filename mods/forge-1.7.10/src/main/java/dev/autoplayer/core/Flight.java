package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * From the pad to another planet: the server puts the rocket up, checks it and lets the player in, then the jump key starts the countdown,
 * and high up a screen asks for the planet. Can go on from any of these steps, for example when the planet was refused.
 */
public final class Flight implements Errand {
    public interface Ship {
        /** Sits in a rocket. */
        boolean aboard();
        /** 0 on the pad, 1 while it counts down, 2 in the air. */
        int phase();
        /** The screen with the planets is open. */
        boolean choosing();
        /** All names of each planet that this rocket reaches. The first is the one to show. */
        List<List<String>> planets();
        boolean fly(int planet);
        void jump(boolean on);
    }
    /** The countdown takes 400 ticks and the way up about 1200. */
    static final int BOARD = 100, START = 300, RISE = 6000, LEAVE = 400;

    private final Ship ship;
    private final Ask ask;
    private final Command command;
    private boolean asked, started, chosen;
    private int waited;

    public Flight(Ship ship,Ask ask,Command command) {
        this.ship = ship;
        this.ask = ask;
        this.command = command;
        asked = ship.choosing() || ship.aboard() && ship.phase()>0;
        started = asked;
        Go.check(!asked || !command.note.isEmpty(),"Name the planet");
    }
    /** Which planet is meant, or -1. Capitals and spaces do not count. */
    static int match(List<List<String>> planets,String wish) {
        for (int i=0;i<planets.size();i++) for (String name : planets.get(i)) if (plain(name).equals(plain(wish))) return i;
        return -1;
    }
    private static String plain(String name) { return name.toLowerCase(java.util.Locale.ROOT).replaceAll("[ _'.-]",""); }
    /** The same rule for the server, which checks the name before the start. */
    public static boolean means(String name,String wish) { return plain(name).equals(plain(wish)); }

    @Override public boolean tough() { return ship.aboard() || ship.choosing() || chosen; }
    @Override public void end() { ship.jump(false); }
    @Override public Map<String,Object> tick() {
        if (!asked) {
            Map<String,Object> row = ask.of(command);
            if (row==null) return null;
            if (command.note.isEmpty()) return row;
            asked = true;
            waited = 0;
        }
        waited++;
        if (chosen) {
            // The answer of a flight that works never comes: the new world opens a new session, and the landing starts there.
            Go.check(waited<LEAVE,"The server did not let the rocket leave");
            return null;
        }
        if (ship.choosing()) {
            List<List<String>> planets = ship.planets();
            int to = match(planets,command.note);
            List<String> names = new ArrayList<>();
            for (List<String> p : planets) names.add(p.get(0));
            Go.check(to>=0,"No way to "+command.note+" from here. Call launch again with one of "+names);
            // The screen needs a moment before it takes a click.
            if (waited%20!=0) return null;
            Go.check(ship.fly(to),"The screen refused "+command.note);
            chosen = true;
            waited = 0;
            return null;
        }
        if (!ship.aboard()) {
            Go.check(started ? waited<LEAVE : waited<BOARD,started ? "Fell out of the rocket" : "Did not get into the rocket");
            return null;
        }
        if (ship.phase()==0) {
            Go.check(waited<START,"The rocket does not start. Look at the fuel");
            // A new press each time. The key must be seen going up in between.
            ship.jump(waited%20>=10 && waited%20<14);
            return null;
        }
        if (!started) { started = true; waited = 0; ship.jump(false); }
        Go.check(waited<RISE,"The rocket never reached space");
        return null;
    }
    static Map<String,Object> row(Object... pairs) {
        Map<String,Object> m = new LinkedHashMap<>();
        for (int i=0;i<pairs.length;i+=2) m.put((String) pairs[i],pairs[i+1]);
        return m;
    }
}
