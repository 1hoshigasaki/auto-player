package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.TreeSet;

/**
 * The sums of a census, one for each chunk: what stands, what is stored and what the power does. By chunk, because a base is never loaded as a whole,
 * and whoever puts several counts together must know what is new, what is old, and what is there twice.
 * What nobody has seen has no entry, so nobody takes it for zero.
 */
public final class Tally {
    /** Blocks to each side of the middle. */
    public static final int RANGE = 96, LEAST = 16, MOST = 160;
    /** Kinds of goods, and machines with a row of their own, in one chunk or network. */
    static final int KINDS = 8000, ROWS = 2000;

    private static final class Part {
        final Map<String,Object> blocks = new TreeMap<>(), stock = new LinkedHashMap<>();
        final Map<String,long[]> tanks = new TreeMap<>();
        final List<Object> machines = new ArrayList<>(), reactors = new ArrayList<>();
        final TreeSet<String> seeds = new TreeSet<>();
        final long[] slots = new long[2], store = new long[2];
        long full, made, drawn;
        int plants, stores;
        Map<String,Object> network;

        Map<String,Object> report(int[] at) {
            Map<String,Object> all = GridJobs.row("at",at);
            if (!blocks.isEmpty()) all.put("blocks",blocks);
            if (!machines.isEmpty()) all.put("machines",machines);
            if (plants>0 || drawn>0) all.put("power",GridJobs.row("plants",plants,"full",full,"made",made,"drawn",drawn));
            if (stores>0) all.put("stored",store);
            if (!tanks.isEmpty()) all.put("tanks",tanks);
            if (!reactors.isEmpty()) all.put("reactors",reactors);
            if (!stock.isEmpty()) all.put("stock",stock);
            if (slots[1]>0) all.put("slots",slots);
            if (!seeds.isEmpty()) all.put("seeds",new ArrayList<>(seeds));
            if (network!=null) all.put("network",network);
            return all;
        }
    }
    private final Map<Long,Part> parts = new LinkedHashMap<>();
    private final Map<Long,int[]> dark = new LinkedHashMap<>();
    private final TreeSet<String> failed = new TreeSet<>();
    private int cx, cz;
    private boolean cut;

    /** Chunks that the square touches, the nearest first. */
    public static List<int[]> chunks(int x,int z,int range) {
        List<int[]> all = new ArrayList<>();
        for (int a=x-range>>4;a<=x+range>>4;a++) for (int b=z-range>>4;b<=z+range>>4;b++) all.add(new int[]{a,b});
        int cx = x>>4, cz = z>>4;
        all.sort((a,b) -> Integer.compare(Math.max(Math.abs(a[0]-cx),Math.abs(a[1]-cz)),Math.max(Math.abs(b[0]-cx),Math.abs(b[1]-cz))));
        return all;
    }
    private static long key(int cx,int cz) { return (long) cx<<32 | cz & 0xffffffffL; }
    /** All that follows belongs to this chunk. */
    public void open(int cx,int cz) { this.cx = cx; this.cz = cz; }
    private Part part() { return parts.computeIfAbsent(key(cx,cz),k -> new Part()); }
    /** This chunk is not loaded, or a machine there has not looked at its own walls yet. */
    public void dark() { dark.put(key(cx,cz),new int[]{cx,cz}); }
    /** This kind of block could not be read. */
    public void failed(String kind) { failed.add(kind); }

    public void block(String id) { GridJobs.add(part().blocks,id,1,KINDS); }
    public void machine(Map<String,Object> row) { if (part().machines.size()<ROWS) part().machines.add(row); else cut = true; }
    /** Able: it works now, or it only rests because its buffer is full. Only then its power counts. */
    public void plant(long rated,long now,boolean able) {
        Part p = part();
        p.plants++;
        if (able) p.full = GridJobs.plus(p.full,rated);
        p.made = GridJobs.plus(p.made,now);
    }
    public static boolean able(boolean active,long stored,long room) { return active || room>0 && stored>=room/2; }
    public void drawn(long eu) { if (eu>0) part().drawn = GridJobs.plus(part().drawn,eu); }
    public void battery(long stored,long room) {
        Part p = part();
        p.stores++;
        p.store[0] = GridJobs.plus(p.store[0],stored);
        p.store[1] = GridJobs.plus(p.store[1],room);
    }
    public void tank(String fluid,long litres,long room) {
        long[] t = part().tanks.computeIfAbsent(fluid,k -> new long[2]);
        t[0] = GridJobs.plus(t[0],litres);
        t[1] = GridJobs.plus(t[1],room);
    }
    public void reactor(Map<String,Object> row) { part().reactors.add(row); }
    public void seed(String crop) { if (!crop.isEmpty()) part().seeds.add(crop); }

    private void add(Map<String,Object> to,String name,long count) { if (count>0 && to.size()>=KINDS && !to.containsKey(name)) cut = true; GridJobs.add(to,name,count,KINDS); }
    /** In a chest, a drawer or a tank. */
    public void chest(String name,long count) { add(part().stock,name,count); }
    public void slots(int free,int all) { part().slots[0] += free; part().slots[1] += all; }
    /**
     * An AE2 network, noted in one chunk only. Stores are the chunks of its drives and storage buses. When one of them is dark, a part of the goods is missing.
     * Room is used bytes, all bytes, used types, all types of the cells for items, and null without power, when nobody can say what is in it.
     */
    public void network(String id,int nodes,List<int[]> stores,long[] room) {
        Map<String,Object> net = GridJobs.row("id",id,"nodes",nodes,"powered",room!=null,"stores",stores);
        if (room!=null) net.put("stock",new LinkedHashMap<String,Object>());
        if (room!=null && kinds(room)!=null) net.put("slots",kinds(room));
        part().network = net;
    }
    @SuppressWarnings("unchecked")
    public void stored(String name,long count) { add((Map<String,Object>) part().network.get("stock"),name,count); }

    /** Free and all kinds that fit into the cells. The scarcer of bytes and types decides. */
    static long[] kinds(long[] room) {
        if (room[1]<=0 || room[3]<=0) return null;
        double share = Math.min(1-(double) room[0]/room[1],1-(double) room[2]/room[3]);
        return new long[]{(long) Math.floor(room[3]*Math.max(0,share)),room[3]};
    }
    public Map<String,Object> report() {
        List<Object> all = new ArrayList<>();
        for (Map.Entry<Long,Part> e : parts.entrySet()) if (!dark.containsKey(e.getKey())) {
            Map<String,Object> row = e.getValue().report(new int[]{(int) (e.getKey()>>32),e.getKey().intValue()});
            if (row.size()>1) all.add(row);
        }
        Map<String,Object> said = GridJobs.row("dark",new ArrayList<>(dark.values()),"chunks",all);
        if (!failed.isEmpty()) said.put("failed",new ArrayList<>(failed));
        if (cut) said.put("cut",true);
        return said;
    }
}
