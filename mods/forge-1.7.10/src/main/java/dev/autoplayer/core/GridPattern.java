package dev.autoplayer.core;

import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Turns a recipe into what goes on a pattern. Keys are a name and, for things with NBT, its mark in braces. */
public final class GridPattern {
    public static final int SURE = 10000;

    /** An ingredient or a product. Chance 0 has to be there and stays, like a mold or a circuit. */
    public static final class Part {
        final List<String> any;
        final long count;
        final int chance;
        public Part(List<String> any,long count,int chance) { this.any = any; this.count = count; this.chance = chance; }
    }
    /** What the network has. */
    public interface Stock {
        long stored(String key);
        boolean craftable(String key);
    }

    public static String plain(String key) { return key.indexOf('{')<0 ? key : key.substring(0,key.indexOf('{')); }

    /** What the caller wants, then what the network has most of, then what it can craft, then the usual choice of the recipe. */
    public static String choose(List<String> any,Collection<String> wanted,Stock stock) {
        if (any.isEmpty()) throw new IllegalArgumentException("An ingredient has no item");
        for (String key : any) if (wanted.contains(plain(key))) return key;
        String best = null;
        long most = 0;
        for (String key : any) if (stock.stored(key)>most) { most = stock.stored(key); best = key; }
        if (best!=null) return best;
        for (String key : any) if (stock.craftable(key)) return key;
        return any.get(0);
    }
    public static Map<String,Long> inputs(List<Part> parts,int runs,Collection<String> wanted,Stock stock) {
        Map<String,Long> all = new LinkedHashMap<>();
        for (Part part : parts) {
            if (part.chance<=0) continue;
            if (part.chance<SURE) throw new IllegalArgumentException("An ingredient is used up by chance");
            all.merge(choose(part.any,wanted,stock),part.count*runs,Long::sum);
        }
        return all;
    }
    /**
     * Only sure results, because a job would wait for the others for ever. The product comes first: that is what orders ask for.
     * Product may be empty.
     */
    public static Map<String,Long> outputs(List<Part> parts,int runs,String product) {
        Map<String,Long> sure = new LinkedHashMap<>();
        for (Part part : parts) if (part.chance>=SURE) sure.merge(part.any.get(0),part.count*runs,Long::sum);
        if (sure.isEmpty() && !product.isEmpty()) sure = lucky(parts,runs,product);
        if (sure.isEmpty()) throw new IllegalArgumentException("The recipe has no sure result");
        if (product.isEmpty()) return sure;
        Map<String,Long> all = new LinkedHashMap<>();
        for (Map.Entry<String,Long> e : sure.entrySet()) if (all.isEmpty() && plain(e.getKey()).equals(product)) all.put(e.getKey(),e.getValue());
        if (all.isEmpty()) throw new IllegalArgumentException("This recipe does not surely make "+product);
        for (Map.Entry<String,Long> e : sure.entrySet()) all.putIfAbsent(e.getKey(),e.getValue());
        return all;
    }
    /**
     * The same, but a word like -water in wanted leaves out that side product. It still comes back into storage, only no job counts on it.
     * Else a job can wait for the water of an acid that needs this water first.
     */
    public static Map<String,Long> outputs(List<Part> parts,int runs,String product,Collection<String> wanted) {
        Map<String,Long> all = outputs(parts,runs,product), kept = new LinkedHashMap<>();
        for (Map.Entry<String,Long> e : all.entrySet()) if (kept.isEmpty() || !wanted.contains("-"+plain(e.getKey()))) kept.put(e.getKey(),e.getValue());
        return kept;
    }
    /** Nothing but chances: many runs in one pattern, and it promises only what practically always comes. The rest is extra. */
    private static Map<String,Long> lucky(List<Part> parts,int runs,String product) {
        Map<String,Long> all = new LinkedHashMap<>();
        for (Part part : parts) {
            if (part.chance<=0 || !plain(part.any.get(0)).equals(product)) continue;
            int sure = least(runs,(double) part.chance/SURE);
            if (sure==0) throw new IllegalArgumentException("Too few runs to promise "+product);
            all.put(part.any.get(0),sure*part.count);
            break;
        }
        return all;
    }
    /** So many hits come at least, but for one time in 100000. The same as Odds in the 1.20.1 bridge. */
    static int least(int runs,double chance) {
        double term = Math.pow(1-chance,runs), total = 0;
        for (int k=0;k<runs;k++) {
            total += term;
            if (total>=1e-5) return k;
            term *= (double) (runs-k)/(k+1)*chance/(1-chance);
        }
        return runs;
    }

    /** Place in the grid of 3 by 3 for part i of a recipe that is this wide. */
    public static int cell(int i,int width) { return i/width*3+i%width; }
}
