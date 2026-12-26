package dev.autoplayer.core;

import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** Eats until the bar is nearly full, or holds the healing axe when the bag has one. Stands still and sneaks, so it never slips off an edge. */
final class Eat implements Job {
    private static final int LONG = 1800;
    private final Body body;
    private final String wish;
    private final Map<String,Integer> eaten = new LinkedHashMap<>();
    private final Set<String> refused = new HashSet<>();
    private String bite;
    private int ticks, had, before, chewed, fails, pause, most = -1, idle;
    private boolean axe, dull;

    Eat(Body body,String wish) {
        this.body = body;
        this.wish = wish;
        Go.check(body.hunger()<Meal.FULL,"Not hungry");
        Go.check(able(body,wish),wish.isEmpty() ? "Nothing fit to eat in the bag" : "Cannot eat "+wish+" now");
    }
    static boolean able(Body body,String wish) {
        return wish.isEmpty() && body.held(Meal.AXE)>0 || Meal.pick(body.foods(),body.hunger(),wish,Collections.<String>emptySet())!=null;
    }
    @Override public String name() { return "Eating"; }

    @Override public String tick() {
        body.keys(false,false,true);
        int hunger = body.hunger();
        if (++ticks>LONG) return finish();
        if (bite!=null) return chew(hunger);
        if (pause>0) { pause--; return null; }
        if (hunger>=Meal.FULL) return finish();
        if (wish.isEmpty() && !dull && body.held(Meal.AXE)>0) {
            if (hunger>most) { most = hunger; idle = 0; }
            else if (++idle>240) { dull = true; return null; }  // It gives a point every two seconds. This one does not.
            axe = true;
            if (!body.hold(Meal.AXE)) dull = true;
            return null;
        }
        Meal.Food next = !wish.isEmpty() && !eaten.isEmpty() ? null : Meal.pick(body.foods(),hunger,wish,refused);
        if (next==null) return finish();
        bite = next.id;
        had = body.held(bite);
        before = hunger;
        chewed = fails = 0;
        return null;
    }
    private String chew(int hunger) {
        // Let go in the same tick. A held button would click on whatever is in front.
        if (body.held(bite)<had || hunger>before) {
            body.rest();
            eaten.merge(bite,1,Integer::sum);
            bite = null;
            pause = 10;
            return null;
        }
        if (!body.eat(bite)) fails++;
        if (++chewed>200 || fails>20) {
            body.rest();
            refused.add(bite);
            bite = null;
            pause = 10;
        }
        return null;
    }
    private String finish() {
        body.rest();
        body.keys(false,false,false);
        StringBuilder text = new StringBuilder();
        for (Map.Entry<String,Integer> e : eaten.entrySet()) text.append(text.length()>0 ? ", " : "Ate ").append(e.getValue()).append(" × ").append(e.getKey());
        if (text.length()==0) text.append(axe && !dull ? "Fed by the healing axe" : "Could not eat");
        return text+". Hunger "+body.hunger();
    }
}
