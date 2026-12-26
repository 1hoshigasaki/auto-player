package dev.autoplayer.core;

import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Tests of the bee rules. Own main, so it runs without the other tests. */
public final class BeesTests {
    interface Test { void run() throws Exception; }
    private static final Map<String,Test> ALL = new LinkedHashMap<>();
    private static void yes(boolean ok,Object what) { if (!ok) throw new AssertionError(String.valueOf(what)); }
    private static void same(Object want,Object got) { if (!String.valueOf(want).equals(String.valueOf(got))) throw new AssertionError("Expected "+want+" but got "+got); }
    private static final String F = "forestry.speciesForest", M = "forestry.speciesMarshy";
    private static Bees.Bee bee(Bees.Role role,String one,String two,String effect) { return new Bees.Bee(role,true).gene(0,one,two).gene(13,effect,effect); }
    private static Bees.Bee calm(Bees.Role role,String one,String two) { return bee(role,one,two,"forestry.effectNone"); }

    static {
        ALL.put("reads genes by number",() -> {
            Bees.Bee b = calm(Bees.Role.PRINCESS,F,M).gene(3,"high","low").gene(6,"x","x").gene(99,"x","x");
            same(F,b.species());
            yes(!b.pure(),"a hybrid is not pure");
            same("[SPECIES, EFFECT, FERTILITY]",((Map<?,?>) b.row().get("genes")).keySet());
        });
        ALL.put("hides genes before the analysis",() -> {
            Map<String,Object> row = new Bees.Bee(Bees.Role.DRONE,false).gene(0,F,F).row();
            same("[role, species, analyzed]",row.keySet());
        });
        ALL.put("a bee without genes is no trouble",() -> {
            Bees.Bee b = new Bees.Bee(Bees.Role.DRONE,false);
            same("",b.species());
            yes(!b.pure(),"nothing is not pure");
            yes(Bees.danger(b,0)!=null,"unknown effect needs the suit");
        });
        ALL.put("a harmful effect needs the whole suit",() -> {
            Bees.Bee bad = bee(Bees.Role.PRINCESS,F,F,"forestry.effectMiasmic");
            yes(Bees.danger(bad,3)!=null,"three pieces are not enough");
            same(null,Bees.danger(bad,4));
            same(null,Bees.danger(calm(Bees.Role.PRINCESS,F,F),0));
            Bees.Bee hidden = new Bees.Bee(Bees.Role.PRINCESS,true).gene(13,"forestry.effectNone","forestry.effectMiasmic");
            yes(Bees.danger(hidden,0)!=null,"the hidden allele counts, the daughter can show it");
        });
        ALL.put("slots of the housings",() -> {
            boolean[] none = new boolean[12], some = new boolean[12];
            same(0,Bees.slot(Bees.House.APIARY,Bees.Role.PRINCESS,none));
            same(1,Bees.slot(Bees.House.BEE_HOUSE,Bees.Role.DRONE,none));
            same(5,Bees.slot(Bees.House.INDUSTRIAL,Bees.Role.PRINCESS,none));
            same(6,Bees.slot(Bees.House.INDUSTRIAL,Bees.Role.DRONE,none));
            some[0] = some[9] = true;
            same(-1,Bees.slot(Bees.House.APIARY,Bees.Role.PRINCESS,some));
            same(10,Bees.slot(Bees.House.APIARY,Bees.Role.FRAME,some));
            same(-1,Bees.slot(Bees.House.BEE_HOUSE,Bees.Role.FRAME,none));
            same(-1,Bees.slot(Bees.House.APIARY,Bees.Role.OTHER,none));
        });
        ALL.put("only results are taken",() -> {
            for (int i=0;i<12;i++) same(i>=2 && i<=8,Bees.result(Bees.House.APIARY,i));
            yes(!Bees.result(Bees.House.INDUSTRIAL,5),"the queen stays");
        });
        ALL.put("keeps the last princess",() -> {
            Bees.Bee p = calm(Bees.Role.PRINCESS,F,F), own = calm(Bees.Role.DRONE,F,F), other = calm(Bees.Role.DRONE,M,M);
            List<Bees.Bee> none = Collections.emptyList();
            same(null,Bees.risk(p,own,none));
            same(null,Bees.risk(p,null,none));
            yes(Bees.risk(p,other,none)!=null,"last one");
            yes(Bees.risk(p,other,Arrays.asList(own,calm(Bees.Role.PRINCESS,F,M)))!=null,"drones and hybrids do not count");
            same(null,Bees.risk(p,other,Arrays.asList(calm(Bees.Role.QUEEN,F,F))));
            same(null,Bees.risk(calm(Bees.Role.PRINCESS,F,M),other,none));
            yes(Bees.risk(p,calm(Bees.Role.DRONE,F,M),none)!=null,"a hybrid drone spoils the line too");
        });
        ALL.put("the cheapest scanner",() -> {
            same("kit",Bees.scanner(true,0,1,true,5));
            same("kit",Bees.scanner(true,3,0,false,0));
            same("beealyzer",Bees.scanner(true,0,0,true,1));
            same(null,Bees.scanner(false,0,64,true,0));
            same(0,Bees.refill(1,64));
            same(64,Bees.refill(0,200));
            same(5,Bees.refill(0,5));
        });
        ALL.put("knows hives",() -> {
            yes(Bees.hive("Forestry:beehives:1"),"forest hive");
            yes(Bees.hive("Forestry:beehives"),"without a number");
            yes(!Bees.hive("minecraft:chest:0"),"chest");
        });
        ALL.put("errors are sorted once",() -> same("[a, b]",Bees.errors(Arrays.asList("b","a","b"))));
    }

    public static void main(String[] args) {
        int failed = 0, ran = 0;
        for (Map.Entry<String,Test> t : ALL.entrySet()) {
            if (args.length>0 && !t.getKey().contains(args[0])) continue;
            ran++;
            try { t.getValue().run(); System.out.println("ok    "+t.getKey()); }
            catch (Throwable e) { failed++; System.out.println("FAIL  "+t.getKey()+": "+e); }
        }
        System.out.println(ran-failed+" of "+ran+" passed");
        System.exit(failed>0 || ran==0 ? 1 : 0);
    }
}
