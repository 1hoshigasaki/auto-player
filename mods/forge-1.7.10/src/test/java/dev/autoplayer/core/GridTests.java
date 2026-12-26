package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** The AE2 decisions that need no game. */
public final class GridTests {
    /** A place with monsters as {id, gap, health, most}. Each hit takes 7. */
    private static final class Ring implements Fight.Arena {
        final java.util.List<double[]> foes = new java.util.ArrayList<>();
        final double full;
        double hp, bite;
        int hits;
        boolean armed = true;
        Ring(double hp) { this.hp = full = hp; }
        Map<String,Object> run(String json) {
            Fight f = new Fight(this,Command.parse(json));
            for (int i=0;i<20000;i++) { Map<String,Object> r = f.tick(); if (r!=null) return r; }
            throw new AssertionError("It never ends");
        }
        @Override public java.util.List<Fight.Foe> foes(String name,double range) {
            java.util.List<Fight.Foe> all = new java.util.ArrayList<>();
            for (double[] f : foes) if (f[1]<=range && f[2]>0) all.add(new Fight.Foe((int) f[0],"Zombie",f[1],f[2],f[3],true,false));
            all.sort(java.util.Comparator.comparingDouble(f -> f.gap));
            return all;
        }
        private double[] of(Fight.Foe foe) { for (double[] f : foes) if (f[0]==foe.id) return f; return null; }
        @Override public double health() { return hp; }
        @Override public double most() { return full; }
        @Override public boolean arm(String item) { return armed; }
        @Override public boolean ranged() { return false; }
        @Override public void shoot(Fight.Foe foe) {}
        @Override public void hit(Fight.Foe foe) { hits++; of(foe)[2] -= 7; hp -= bite; }
        @Override public void face(Fight.Foe foe) {}
        @Override public void step(Fight.Foe foe,boolean away) { of(foe)[1] += away ? .2 : -.2; }
        @Override public void still() {}
    }
    private interface Test { void run() throws Exception; }
    private static final Map<String,Test> ALL = new LinkedHashMap<>();
    private static final List<String> NONE = Collections.emptyList();

    private static void yes(boolean ok,Object what) { if (!ok) throw new AssertionError(String.valueOf(what)); }
    private static void same(Object want,Object got) { if (!String.valueOf(want).equals(String.valueOf(got))) throw new AssertionError("Expected "+want+" but got "+got); }
    private static void fails(String part,Test test) throws Exception {
        try { test.run(); }
        catch (IllegalArgumentException e) { yes(e.getMessage().contains(part),"Said "+e.getMessage()); return; }
        throw new AssertionError("Expected: "+part);
    }
    private static GridPattern.Part part(int count,int chance,String... any) { return new GridPattern.Part(Arrays.asList(any),count,chance); }
    /** Has 5 a and 9 b, can craft c. */
    private static final GridPattern.Stock STOCK = new GridPattern.Stock() {
        @Override public long stored(String key) { return key.equals("m:a:0") ? 5 : key.equals("m:b:0") ? 9 : 0; }
        @Override public boolean craftable(String key) { return key.equals("m:c:0"); }
    };
    private static GridJobs.Cpu cpu(boolean busy,boolean adds,long bytes,long used) { return new GridJobs.Cpu(busy,adds,bytes,used); }

    static {
        ALL.put("words: limits",() -> {
            same(0,GridWords.least("ae_filter"));
            same(0,GridWords.least("ae_tunnel"));
            same(1,GridWords.least("ae_request"));
            same(1000000,GridWords.most("ae_request"));
            same(65535,GridWords.most("ae_tunnel"));
            same(1024,GridWords.most("ae_pattern"));
            same(64,GridWords.most("ae_take"));
        });
        ALL.put("words: a bar in a mod name stays",() -> {
            same(Arrays.asList("craft:0123456789abcdef","BuildCraft|Core:engine:1","fluid:water"),GridWords.split("craft:0123456789abcdef|BuildCraft|Core:engine:1|fluid:water"));
            same(Arrays.asList("m:a:0"),GridWords.split("m:a:0"));
        });
        ALL.put("words: every name is checked",() -> {
            yes(GridWords.sound("recipe:00ff|gregtech:gt.metaitem.01:11308"),"Refused a good one");
            yes(!GridWords.sound("recipe:00ff|nonsense"),"Took a word without a colon");
            yes(!GridWords.sound("recipe:00ff|"),"Took an empty end");
            yes(!GridWords.sound(""),"Took nothing");
            yes(!GridWords.sound("recipe:00ff|m:a:32767"),"Took any damage");
            StringBuilder text = new StringBuilder("r:0|m:p");
            for (int i=0;i<20;i++) text.append("|m:w").append(i);
            yes(GridWords.sound(text.toString()),"Refused 20 wishes");
            yes(!GridWords.sound(text+"|m:more"),"Took 21 wishes");
        });
        ALL.put("words: settings",() -> {
            same("[blocking_mode, yes]",Arrays.toString(GridWords.setting("ae2:blocking_mode/yes")));
            same("BLOCK",GridWords.settingName("blocking_mode"));
            same("FUZZY_MODE",GridWords.settingName("fuzzy_mode"));
            same(-20,GridWords.number("-20"));
            fails("Expected a number",() -> GridWords.number("2x"));
            fails("Write it like",() -> GridWords.setting("ae2:priority"));
            fails("Write it like",() -> GridWords.setting("ae2:priority/"));
        });
        ALL.put("words: only AE2 parts",() -> {
            yes(GridWords.ours("appliedenergistics2:tile.BlockDrive:0") && GridWords.ours("ae2fc:fluid_interface:0"),"Refused AE2");
            yes(!GridWords.ours("gregtech:gt.blockmachines:15") && !GridWords.ours("ae2:drive"),"Took another mod");
        });

        ALL.put("slots: cards open more",() -> {
            same(1,GridSlots.bus(0,false,9));
            same(5,GridSlots.bus(1,false,9));
            same(9,GridSlots.bus(4,false,9));
            same(0,GridSlots.bus(2,true,9));
            same(18,GridSlots.storage(0,false,63));
            same(63,GridSlots.storage(5,false,63));
            same(0,GridSlots.storage(5,true,63));
            same(18,GridSlots.patterns(2,9,36));
            same(36,GridSlots.patterns(9,9,36));
            same(0,GridSlots.patterns(-1,9,36));
        });
        ALL.put("slots: known, free or none",() -> {
            String[] held = {"a",null,"b",null};
            same(2,GridSlots.choose(held,4,"b",true));
            same(1,GridSlots.choose(held,4,"c",true));
            same(-1,GridSlots.choose(held,1,"c",true));
            same(-1,GridSlots.choose(held,4,"c",false));
            same(2,GridSlots.choose(held,1,"b",false));  // Left behind when a card came out. It can still go.
        });

        ALL.put("tunnels: numbers",() -> {
            same(0,GridTunnels.number(0));
            for (long f=1766000000000L;f<1766000200000L;f++) { int n = GridTunnels.number(f); yes(n>0 && n<65536,"Out of range at "+f); }
            yes(GridTunnels.number(-1)>0 && GridTunnels.number(0xffffL)>0,"A tunnel with a frequency looks free");
        });
        ALL.put("tunnels: pairing",() -> {
            long[] in = {1766000000001L,0,1766000000777L};
            same(2,GridTunnels.input(in,GridTunnels.number(in[2])));
            same(-1,GridTunnels.input(new long[]{0},0));
            same(-1,GridTunnels.input(new long[0],5));
            fails("Two inputs",() -> GridTunnels.input(new long[]{7,7},GridTunnels.number(7)));
        });
        ALL.put("tunnels: a new number is free",() -> {
            Collection<Long> taken = new ArrayList<>();
            for (int i=0;i<500;i++) {
                long f = GridTunnels.fresh(1766000000000L,taken);
                for (long other : taken) yes(GridTunnels.number(other)!=GridTunnels.number(f),"Same number twice");
                taken.add(f);
            }
            same(9L,GridTunnels.fresh(9,Collections.<Long>emptyList()));
        });

        ALL.put("jobs: why an order was refused",() -> {
            same("NO_CPU_FOUND",GridJobs.refusal(Collections.<GridJobs.Cpu>emptyList(),1));
            same("NO_SUITABLE_CPU_FOUND",GridJobs.refusal(Arrays.asList(cpu(true,false,9999,0),cpu(false,false,100,0)),101));
            same("MISSING_INGREDIENT",GridJobs.refusal(Arrays.asList(cpu(false,false,100,0)),100));
            same("MISSING_INGREDIENT",GridJobs.refusal(Arrays.asList(cpu(true,true,100,40)),60));
            same("NO_SUITABLE_CPU_FOUND",GridJobs.refusal(Arrays.asList(cpu(true,true,100,40)),61));
        });
        ALL.put("jobs: only idle ones may go",() -> {
            yes(GridJobs.idle(true,0,false),"An idle job stayed");
            yes(!GridJobs.idle(true,1,false),"A machine still works for it");
            yes(!GridJobs.idle(false,0,false) && !GridJobs.idle(true,0,true),"Took a free or a paused one");
        });
        ALL.put("jobs: sums",() -> {
            Map<String,Object> open = new LinkedHashMap<>();
            GridJobs.add(open,"a",3,2);
            GridJobs.add(open,"b",0,2);
            GridJobs.add(open,"a",4,2);
            GridJobs.add(open,"b",1,2);
            GridJobs.add(open,"c",1,2);
            same("{a=7, b=1}",open.toString());
            same(4L,GridJobs.missing(10,6));
            same(0L,GridJobs.missing(10,60));
            same("[11, 9223372036854775807, 3, 126]",Arrays.toString(GridJobs.room(Arrays.asList(new long[]{1,Long.MAX_VALUE,1,63},new long[]{10,Long.MAX_VALUE,2,63}))));
            same(72,GridJobs.channels(Arrays.asList(32,8,32)));
        });
        ALL.put("jobs: pages",() -> {
            yes(GridJobs.shown(0,1) && GridJobs.shown(499,1) && !GridJobs.shown(500,1) && GridJobs.shown(500,2),"Wrong page");
        });

        ALL.put("pattern: which item",() -> {
            List<String> any = Arrays.asList("m:x:0","m:a:0","m:b:0","m:c:0");
            same("m:x:0",GridPattern.choose(any,Arrays.asList("m:x:0"),STOCK));
            same("m:b:0",GridPattern.choose(any,NONE,STOCK));
            same("m:c:0",GridPattern.choose(Arrays.asList("m:x:0","m:c:0"),NONE,STOCK));
            same("m:x:0",GridPattern.choose(Arrays.asList("m:x:0","m:y:0"),NONE,STOCK));
            same("m:d:0{12ab}",GridPattern.choose(Arrays.asList("m:x:0","m:d:0{12ab}"),Arrays.asList("m:d:0"),STOCK));
            fails("has no item",() -> GridPattern.choose(NONE,NONE,STOCK));
        });
        ALL.put("pattern: inputs",() -> {
            same("{m:a:0=12, fluid:water=4000}",GridPattern.inputs(Arrays.asList(part(1,10000,"m:a:0"),part(1,0,"m:mold:3"),part(1000,10000,"fluid:water"),part(2,10000,"m:a:0")),4,NONE,STOCK).toString());
            fails("by chance",() -> GridPattern.inputs(Arrays.asList(part(1,5000,"m:a:0")),1,NONE,STOCK));
        });
        ALL.put("pattern: sure results, the product first",() -> {
            List<GridPattern.Part> out = Arrays.asList(part(1,10000,"m:a:0"),part(3,10000,"m:b:0"),part(1,900,"m:c:0"));
            same("{m:a:0=2, m:b:0=6}",GridPattern.outputs(out,2,"").toString());
            same("{m:b:0=6, m:a:0=2}",GridPattern.outputs(out,2,"m:b:0").toString());
            same("{m:b:0=6}",GridPattern.outputs(out,2,"m:b:0",Arrays.asList("-m:a:0","-m:b:0","m:x:0")).toString());
            same("{m:b:0=6, m:a:0=2}",GridPattern.outputs(out,2,"m:b:0",Arrays.asList("m:a:0")).toString());
            fails("does not surely make m:c:0",() -> GridPattern.outputs(out,2,"m:c:0"));
            fails("no sure result",() -> GridPattern.outputs(Arrays.asList(part(1,900,"m:c:0")),64,""));
        });
        ALL.put("fight: hits, counts and stops",() -> {
            Ring r = new Ring(20);
            r.foes.add(new double[]{1,5,20,20});
            r.foes.add(new double[]{2,8,20,20});
            Map<String,Object> end = r.run("{\"action\":\"fight\",\"session\":\"s\",\"count\":2}");
            same("{Zombie=2}",end.get("down"));
            yes(r.hits==6,"Hits "+r.hits);
        });
        ALL.put("fight: leaves in time and lets strong and calm ones be",() -> {
            Ring r = new Ring(20);
            r.foes.add(new double[]{1,2,500,50});
            r.bite = 1;
            yes(String.valueOf(r.run("{\"action\":\"fight\",\"session\":\"s\",\"count\":1}").get("note")).startsWith("Left at"),"It stayed");
            yes(r.hp>=8,"Too late");
            Ring boss = new Ring(40);
            boss.foes.add(new double[]{1,2,300,300});
            yes(String.valueOf(boss.run("{\"action\":\"fight\",\"session\":\"s\",\"count\":1}").get("note")).startsWith("Nothing to fight"),"It took on a boss without being asked");
            yes(Fight.threat(boss)==null,"Not a surprise worth hitting");
            same("{Zombie=1}",boss.run("{\"action\":\"fight\",\"session\":\"s\",\"count\":1,\"creature\":\"Zombie\",\"ticks\":12000}").get("down"));
            yes(!Fight.fair(new Fight.Foe(1,"PigZombie",1,20,20,true,false)),"Pigmen come in crowds");
        });
        ALL.put("fight: stays in its room",() -> {
            Ring r = new Ring(20);
            r.foes.add(new double[]{1,9,20,20});
            same("Time is up",r.run("{\"action\":\"fight\",\"session\":\"s\",\"count\":1,\"kind\":\"stay\",\"ticks\":100}").get("note"));
            yes(r.foes.get(0)[1]==9,"It walked");
            fails("No weapon",() -> { Ring e = new Ring(20); e.armed = false; e.run("{\"action\":\"fight\",\"session\":\"s\",\"count\":1}"); });
        });
        ALL.put("tinker: a station, a tool and its parts",() -> {
            Command c = Command.parse("{\"action\":\"tinker\",\"session\":\"s\",\"x\":1,\"y\":2,\"z\":3,\"item\":\"TConstruct:hammer\",\"parts\":[\"minecraft:dye:4\"]}");
            same("TConstruct:hammer|minecraft:dye:4",c.block);
            yes(c.sound(),"The server refuses it");
        });
        ALL.put("pattern: only chances",() -> {
            List<GridPattern.Part> out = Arrays.asList(part(2,5000,"m:c:0"));
            int sure = GridPattern.least(64,.5);
            yes(sure>10 && sure<32,"Promised "+sure+" of 64");
            same("{m:c:0="+2*sure+"}",GridPattern.outputs(out,64,"m:c:0").toString());
            fails("Too few runs",() -> GridPattern.outputs(out,2,"m:c:0"));
            fails("no sure result",() -> GridPattern.outputs(out,64,"m:other:0"));
        });
        ALL.put("pattern: small recipes sit in the corner",() -> {
            same(0,GridPattern.cell(0,2));
            same(3,GridPattern.cell(2,2));
            same(4,GridPattern.cell(3,2));
            same(6,GridPattern.cell(2,1));
            same(8,GridPattern.cell(8,3));
        });
    }

    public static void main(String[] args) {
        int failed = 0;
        for (Map.Entry<String,Test> e : ALL.entrySet()) {
            try { e.getValue().run(); System.out.println("ok   "+e.getKey()); }
            catch (Throwable t) { failed++; System.out.println("FAIL "+e.getKey()+": "+t); }
        }
        System.out.println((ALL.size()-failed)+" of "+ALL.size()+" passed");
        if (failed>0) System.exit(1);
    }
}
