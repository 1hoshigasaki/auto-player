package dev.autoplayer.core;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * A bot that cannot die, but plays as if it could. It takes every hit and sees its real health. Only the last blow is caught:
 * the death goes into the log with all that led to it, and the bot stands up again. Nothing here heals, feeds or protects it before that.
 */
public final class Mortal {
    /** No second death for five seconds, or a lava lake would count twenty a second. */
    public static final int REST = 100;
    /** Two deaths closer than this belong together. */
    static final int NEAR = 1200;
    /** From the third in a row on, the place itself is the trouble. */
    static final int STUCK = 3;
    private static final int CALM = 100;

    public static final class Fate {
        /** One line for the log. Null when the bot is still in its rest after the last death. */
        public final Map<String,Object> line;
        /** Where to put the bot: dimension, x, y, z. Null to let it stand up where it fell. An empty one means the spawn. */
        public final int[] move;
        Fate(Map<String,Object> line,int[] move) { this.line = line; this.move = move; }
    }

    private long last = Long.MIN_VALUE/2, hurt = Long.MIN_VALUE/2;
    private int row, total;
    private int[] safe;

    public int total() { return total; }
    public boolean resting(long tick) { return tick-last<REST; }
    public void hurt(long tick) { hurt = tick; }

    /** Call now and then. Remembers the last place where nothing happened for a while. */
    public void calm(long tick,boolean fine,int dimension,int x,int y,int z) {
        if (fine && tick-hurt>=CALM && tick-last>=CALM) safe = new int[]{dimension,x,y,z};
    }

    /** The last blow. facts are what the game knows: cause, by, health, food, armor, doing and so on. */
    public Fate dies(long tick,String cause,int dimension,int x,int y,int z,Map<String,Object> facts) {
        if (resting(tick)) return new Fate(null,"outOfWorld".equals(cause) ? home() : null);
        row = tick-last<NEAR ? row+1 : 1;
        last = tick;
        total++;
        boolean move = "outOfWorld".equals(cause) || row>=STUCK;
        Map<String,Object> line = new LinkedHashMap<>();
        line.put("tick",tick);
        line.put("cause",cause);
        line.put("dim",dimension);
        line.put("pos",new int[]{x,y,z});
        line.put("row",row);
        line.put("moved",move);
        line.putAll(facts);
        return new Fate(line,move ? home() : null);
    }
    private int[] home() { return safe==null ? new int[0] : safe.clone(); }
}
