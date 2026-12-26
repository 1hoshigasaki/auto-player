package dev.autoplayer.core;

/** Where a dropped item comes down. Numbers of 1.7.10: speed .3 along the look and .1 up, then .04 down each tick and 2 % drag. */
public final class Toss {
    /** Pitch in degrees, down is positive, for a target this far away and this much below the hand. Null when no throw comes within .3 blocks. */
    public static Double pitch(double away,double below) {
        Double best = null;
        double least = .3;
        for (double p=-60;p<=90;p+=.5) {
            double miss = Math.abs(reach(p,below)-away);
            if (miss<least) { least = miss; best = p; }
        }
        return best;
    }
    static double reach(double pitch,double below) {
        double r = Math.toRadians(pitch), v = .3*Math.cos(r), up = -.3*Math.sin(r)+.1, x = 0, y = 0;
        for (int i=0;i<200 && (y>-below || up>0);i++) { up -= .04; x += v; y += up; v *= .98; up *= .98; }
        return x;
    }
}
