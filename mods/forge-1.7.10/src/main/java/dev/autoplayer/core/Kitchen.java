package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/** Works out how to make a dish from what is there, over a few steps at the workbench and in the furnace. */
public final class Kitchen {
    static final int DEEP = 5, TRIES = 3000;
    private static final String ANY = ":32767";

    /** One place in the grid: what may lie there, and whether it stays after the craft, as a pot or a knife does. */
    public static final class Part {
        final Map<String,Boolean> any;
        public Part(Map<String,Boolean> any) { this.any = any; }
        public List<String> used() {
            List<String> all = new ArrayList<>();
            for (Map.Entry<String,Boolean> e : any.entrySet()) if (!e.getValue()) all.add(e.getKey());
            return all;
        }
    }
    public static final class Recipe {
        public final String id, out;
        public final int gives;
        public final boolean oven;
        public final List<Part> parts;
        public Recipe(String id,String out,int gives,boolean oven,List<Part> parts) { this.id = id; this.out = out; this.gives = gives; this.oven = oven; this.parts = parts; }
        /** The same thing in several places counts once, so it is made in one go. */
        private Map<Map<String,Boolean>,Integer> sorts() {
            Map<Map<String,Boolean>,Integer> all = new LinkedHashMap<>();
            for (Part part : parts) all.merge(part.any,1,Integer::sum);
            return all;
        }
    }
    public static final class Step {
        public final Recipe recipe;
        public final int times;
        Step(Recipe recipe,int times) { this.recipe = recipe; this.times = times; }
    }
    public static final class Plan {
        public String dish;
        public int portions;
        public final List<Step> steps = new ArrayList<>();
        /** What it takes from the stock, and the tools that have to be at hand. */
        public final Map<String,Integer> uses = new LinkedHashMap<>();
        public final Set<String> tools = new TreeSet<>();
        private final Map<String,Integer> stock = new HashMap<>(), made = new HashMap<>();

        private Plan copy() {
            Plan p = new Plan();
            p.set(this);
            return p;
        }
        private void set(Plan o) {
            if (o==this) return;
            steps.clear(); steps.addAll(o.steps);
            uses.clear(); uses.putAll(o.uses);
            tools.clear(); tools.addAll(o.tools);
            stock.clear(); stock.putAll(o.stock);
            made.clear(); made.putAll(o.made);
        }
        /** Takes up to so many that fit, first what an earlier step made. */
        private int take(String option,int most) {
            int got = 0;
            for (Map<String,Integer> from : Arrays.asList(made,stock)) for (String id : fitting(option,from)) {
                int n = Math.min(most-got,from.get(id));
                if (n<=0) continue;
                from.merge(id,-n,Integer::sum);
                if (from==stock) uses.merge(id,n,Integer::sum);
                got += n;
            }
            return got;
        }
        private String holds(String option) {
            for (String id : fitting(option,stock)) if (stock.get(id)>0) return id;
            return null;
        }
    }

    private final Map<String,List<Recipe>> makers = new HashMap<>(), kinds = new HashMap<>();
    private final Collection<Recipe> book;
    private int tries;

    public Kitchen(Collection<Recipe> book) {
        this.book = book;
        for (Recipe r : book) {
            makers.computeIfAbsent(r.out,k -> new ArrayList<>()).add(r);
            kinds.computeIfAbsent(kind(r.out),k -> new ArrayList<>()).add(r);
        }
    }
    private static String kind(String id) { return id.substring(0,id.lastIndexOf(':')); }
    /** A damage of 32767 in a recipe means any. */
    private static List<String> fitting(String option,Map<String,Integer> from) {
        if (!option.endsWith(ANY)) return from.containsKey(option) ? Collections.singletonList(option) : Collections.<String>emptyList();
        List<String> all = new ArrayList<>();
        for (String id : from.keySet()) if (kind(id).equals(kind(option))) all.add(id);
        Collections.sort(all);
        return all;
    }

    /** Null when the stock does not reach. */
    public Plan plan(String dish,int portions,Map<String,Integer> stock) {
        tries = TRIES;
        Plan start = new Plan();
        start.stock.putAll(stock);
        Plan done = make(Junk.full(dish),portions,start,DEEP,new HashSet<>());
        if (done==null) return null;
        done.dish = Junk.full(dish);
        done.portions = portions;
        return done;
    }
    /** As many portions as the stock allows, up to this number. */
    public Plan most(String dish,int portions,Map<String,Integer> stock) {
        for (int n=portions;n>0;n /= 2) { Plan p = plan(dish,n,stock); if (p!=null) return p; }
        return null;
    }
    private Plan make(String want,int need,Plan from,int deep,Set<String> open) {
        if (deep==0 || !open.add(want)) return null;
        try {
            for (Recipe r : want.endsWith(ANY) ? kinds.getOrDefault(kind(want),Collections.<Recipe>emptyList()) : makers.getOrDefault(want,Collections.<Recipe>emptyList())) {
                if (--tries<0) return null;
                Plan p = from.copy();
                int times = (need+r.gives-1)/r.gives;
                boolean fine = true;
                for (Map.Entry<Map<String,Boolean>,Integer> e : r.sorts().entrySet()) if (!(fine = fill(e.getKey(),times*e.getValue(),p,deep,open))) break;
                if (!fine) continue;
                p.steps.add(new Step(r,times));
                p.made.merge(r.out,times*r.gives,Integer::sum);
                return p;
            }
            return null;
        } finally { open.remove(want); }
    }
    private boolean fill(Map<String,Boolean> any,int need,Plan p,int deep,Set<String> open) {
        for (Map.Entry<String,Boolean> e : any.entrySet()) if (e.getValue()) {
            String tool = p.holds(e.getKey());
            if (tool!=null) { p.tools.add(tool); return true; }
        }
        for (Map.Entry<String,Boolean> e : any.entrySet()) if (need>0 && !e.getValue()) need -= p.take(e.getKey(),need);
        if (need==0) return true;
        for (Map.Entry<String,Boolean> e : any.entrySet()) if (!e.getValue()) {
            Plan more = make(e.getKey(),need,p,deep-1,open);
            if (more==null) continue;
            p.set(more);
            return p.take(e.getKey(),need)==need;
        }
        return false;
    }

    /** Everything that some amount of the stock could lead to. A quick look that leaves out numbers. */
    private Set<String> leads(Map<String,Integer> stock) {
        Set<String> have = new HashSet<>();
        for (Map.Entry<String,Integer> e : stock.entrySet()) if (e.getValue()>0) { have.add(e.getKey()); have.add(kind(e.getKey())+ANY); }
        for (int round=0;round<DEEP;round++) {
            List<String> more = new ArrayList<>();
            for (Recipe r : book) if (!have.contains(r.out) && lack(r,have).isEmpty()) more.add(r.out);
            if (more.isEmpty()) break;
            for (String id : more) { have.add(id); have.add(kind(id)+ANY); }
        }
        return have;
    }
    private static List<String> lack(Recipe r,Set<String> have) {
        List<String> all = new ArrayList<>();
        for (Part part : r.parts) if (Collections.disjoint(part.any.keySet(),have)) all.add(part.any.keySet().iterator().next());
        return all;
    }
    /** Dishes that can be made now, best first. Harmful ones and those for the healing axe are left out. */
    public List<Plan> menu(List<Meal.Food> dishes,int portions,Map<String,Integer> stock,int most) {
        Set<String> able = leads(stock);
        List<Meal.Food> open = new ArrayList<>();
        for (Meal.Food f : dishes) if (f.now>0 && able.contains(f.id) && !Meal.bad(f.id) && !Meal.kept(f.id)) open.add(f);
        Meal.rank(open);
        List<Plan> all = new ArrayList<>();
        long end = System.nanoTime()+300_000_000L;  // The server waits for this.
        for (Meal.Food f : open) {
            if (all.size()>=most || System.nanoTime()>end) break;
            if (!makers.containsKey(f.id)) continue;
            Plan p = most(f.id,portions,stock);
            if (p!=null) all.add(p);
        }
        return all;
    }
    /** What the closest recipe for this dish still needs. Empty when only the amount is short. */
    public List<String> missing(String dish,Map<String,Integer> stock) {
        Set<String> have = leads(stock);
        List<String> best = null;
        for (Recipe r : makers.getOrDefault(Junk.full(dish),Collections.<Recipe>emptyList())) {
            List<String> lack = lack(r,have);
            if (best==null || lack.size()<best.size()) best = lack;
        }
        Go.check(best!=null,"No recipe for "+dish);
        return best;
    }
}
