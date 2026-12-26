package dev.autoplayer.core;

import java.util.Map;

/** Brings a lander down softly, gets out and empties it. Harder than 2 blocks a tick the lander blows up with everything in it. */
public final class Landing implements Errand {
    public interface Lander {
        boolean aboard();
        boolean ground();
        double y();
        /** Blocks a tick, below zero on the way down. */
        double speed();
        /** Top of the ground below, or -1 while it is not loaded. */
        double floor();
        /** It has an engine. The balloons for Mars have none and need none. */
        boolean steers();
        /** The jump key of the lander, once in this tick. */
        void brake();
        void sneak(boolean on);
        String name();
    }
    /** What one press takes off, less what gravity adds in the same tick. Read in EntityLander: .03 and .008. */
    static final double BRAKE = .022, FAST = 1.7, SOFT = .5;
    static final int LIMIT = 12000, OUT = 200;
    private final Lander lander;
    private final Ask ask;
    private final Command command;
    private final String name;
    private boolean out;
    private int ticks, still;

    public Landing(Lander lander,Ask ask,Command command) {
        this.lander = lander;
        this.ask = ask;
        this.command = command;
        out = !lander.aboard();
        name = lander.name();
    }
    /** Whether to brake now: never too fast to be slow at the ground. */
    static boolean brake(double speed,double height) {
        double v = -speed, most = height<=4 ? SOFT : Math.min(FAST,Math.sqrt(SOFT*SOFT+2*BRAKE*(height-4)*.8));
        return v>most;
    }
    @Override public boolean tough() { return !out; }
    @Override public void end() { lander.sneak(false); }
    @Override public Map<String,Object> tick() {
        if (!out) {
            Go.check(++ticks<LIMIT,"Still in the air");
            if (!lander.aboard()) { out = true; lander.sneak(false); return null; }
            if (!lander.ground()) {
                still = 0;
                lander.sneak(false);
                // Without a known ground count on the highest that worlds have, so it is slow in time.
                double floor = lander.floor();
                if (lander.steers() && brake(lander.speed(),lander.y()-(floor<0 ? 128 : floor))) lander.brake();
                return null;
            }
            Go.check(++still<OUT,"Cannot get out of the "+name);
            lander.sneak(still%10<4);
            return null;
        }
        Map<String,Object> row = ask.of(command.step("unload"));
        if (row==null) return null;
        Map<String,Object> all = Flight.row("landed",ticks>0);
        all.putAll(row);
        return all;
    }
}
