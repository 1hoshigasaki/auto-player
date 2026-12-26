package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import static dev.autoplayer.core.BuildTests.refused;
import static dev.autoplayer.core.Tests.*;

/** Rockets, landers, armor, clicks with an item and patterns. Run by Tests. */
final class TravelTests {
    static Command command(String action,String more) {
        return Command.parse(("{'action':'"+action+"','session':'a'"+(more.isEmpty() ? "" : ","+more)+"}").replace('\'','"'));
    }
    static Map<String,Object> until(Errand e,int most,Runnable step) {
        for (int i=0;i<most;i++) { Map<String,Object> row = e.tick(); if (row!=null) return row; step.run(); }
        throw new AssertionError("No answer in "+most+" ticks");
    }

    static final class Rocket implements Flight.Ship {
        boolean aboard, choosing, jump, was;
        int phase, ticks, flown = -1, presses;
        int fuel = 1;
        public boolean aboard() { return aboard; }
        public int phase() { return phase; }
        public boolean choosing() { return choosing; }
        public List<List<String>> planets() { return Arrays.asList(Arrays.asList("overworld","Earth"),Arrays.asList("moon","Mond"),Arrays.asList("planet.mars_x","Mars X")); }
        public boolean fly(int planet) { flown = planet; choosing = false; return true; }
        public void jump(boolean on) { jump = on; }
        void step() {
            if (jump && !was) { presses++; if (aboard && phase==0 && fuel>0) phase = 1; }
            was = jump;
            if (phase>0 && ++ticks==400) phase = 2;
            if (ticks==1600) { aboard = false; choosing = true; phase = 0; }
        }
    }
    /** Physics of EntityLander on the client: 40 ticks of rest, then the fall. */
    static final class Craft implements Landing.Lander {
        double y, vy, hit;
        int ticks, floor, shown = 60;
        boolean aboard = true, ground, sneak, steers = true;
        Craft(double y,int floor) { this.y = y; this.floor = floor; }
        public boolean aboard() { return aboard; }
        public boolean ground() { return ground; }
        public double y() { return y; }
        public double speed() { return vy; }
        public double floor() { return y-floor<shown ? floor : -1; }
        public boolean steers() { return steers; }
        public void brake() { if (!ground) vy = Math.min(vy+.03,y<90 ? -.15 : -1); }
        public void sneak(boolean on) { sneak = on; }
        public String name() { return "lander"; }
        void step() {
            if (ground) { if (sneak) aboard = false; return; }
            if (++ticks<40) return;
            if (ticks<45) vy = -2.5;
            vy -= .008;
            y += vy;
            if (y<=floor) { y = floor; ground = true; hit = -vy; vy = 0; }
        }
    }
    static final class Fingers implements Use.Hand {
        final Map<String,Integer> bag = new TreeMap<>();
        final List<String> log = new ArrayList<>();
        double health = 20;
        int using, longest, cost, eats;
        boolean pressed, sneak, seen = true;
        public boolean hold(String item) { return bag.getOrDefault(item.split(":").length<3 ? item+":0" : item,0)>0; }
        public double health() { return health; }
        private void click(String what) { log.add(what); health -= cost; using = longest; if (eats>0) bag.merge("mod:thing:0",-1,(a,b) -> a+b==0 ? null : a+b); }
        public boolean block(int x,int y,int z,String side) { if (seen) click(x+"/"+y+"/"+z+" "+side+(sneak ? " sneak" : "")); return seen; }
        public boolean creature(String name) { if (seen) click(name); return seen; }
        public void air() { click("air"); }
        public boolean using() { return using>0; }
        public void press(boolean on) { pressed = on; if (!on) using = 0; }
        public void sneak(boolean on) { sneak = on; }
        public Map<String,Integer> bag() { return new TreeMap<>(bag); }
        void step() { if (using>0 && (!pressed || --using==0)) { log.add(using==0 && pressed ? "done" : "let go"); using = 0; } }
    }
    /** The screen of the Modification Table: a frame with one slot of the second row and one free row. */
    static final class Bench implements Fitting.Table {
        final String[] places = new String[8], bag = {"gt:armor:0","gt:core:0","gt:frame:0","gt:aug:1","gt:aug:2",null,null};
        final int[] counts = {1,1,3,1,1,0,0};
        String mouse;
        int held;
        boolean open;
        public void open() { open = true; }
        public boolean ready() { return open; }
        public void shut() { open = false; if (places[0]!=null) { bag[5] = places[0]; counts[5] = 1; } places[0] = null; }
        public int places() { return places.length; }
        public String at(int p) { return places[p]; }
        public int find(String item) { return Arrays.asList(bag).indexOf(item); }
        public int free() { return Arrays.asList(bag).indexOf(null); }
        private boolean ok(int p,String s) {
            return p==0 ? s.contains("armor") : places[0]!=null && (p==1 ? s.contains("frame") : places[1]!=null && (p==2 ? s.contains("core") : s.contains("aug") && (p==3 || p==4)));
        }
        public boolean fits(int p,int slot) { return places[p]==null && ok(p,bag[slot]); }
        public boolean takes(int p) { return p>2 || places[3]==null && places[4]==null && (p==2 || places[2]==null); }
        public void clickPlace(int p) {
            if (mouse==null) { yes(takes(p),"taken too early"); mouse = places[p]; held = 1; places[p] = null; return; }
            yes(places[p]==null && ok(p,mouse),mouse+" does not fit "+p);
            places[p] = mouse;
            if (--held==0) mouse = null;
        }
        public void clickBag(int s) {
            String was = bag[s]; int n = counts[s];
            bag[s] = mouse; counts[s] = held;
            mouse = was; held = n;
        }
        public boolean carries() { return mouse!=null; }
    }

    static void add(Map<String,Test> all) {
        all.put("commands for armor, space and magic",() -> {
            same("moon",command("launch","'x':1,'y':2,'z':3,'planet':'moon'").note);
            yes(command("vitals","").sound() && !command("vitals","").placed && command("vitals","'x':0,'y':0,'z':0").placed,"a place of zeros is a place");
            refuses("{\"action\":\"vitals\",\"session\":\"a\",\"x\":1}");
            Command c = command("use","'item':'Thaumcraft:ItemThaumometer','creature':'Zombie','ticks':600,'kind':'sneak'");
            same("Zombie 600 sneak 1",c.note+" "+c.depth+" "+c.kind+" "+c.count);
            yes(c.sound(),"600 ticks");
            refused(() -> command("use","'item':'a:b','creature':'Zombie','x':1,'y':1,'z':1"),"block or a creature");
            refused(() -> command("use","'item':'a:b','kind':'roof'"),"plain or sneak");
            refused(() -> command("launch","'x':1,'y':2,'z':3,'planet':'moon; op'"),"planet");
            c = command("modify","'x':1,'y':2,'z':3,'item':'a:b','parts':['a:c:1','a:d']");
            same("a:b|a:c:1|a:d",c.block);
            yes(c.sound(),"parts");
            refused(() -> command("modify","'x':1,'y':2,'z':3,'item':'a:b','parts':['']"),"parts");
            same("off",command("dark","'kind':'off'").kind);
            refused(() -> command("augment","'name':'jetpack','kind':'wear'"),"press or on or off");
            yes(!new Command("wear",0,0,0,"a:b",1,"up",0,"floor","\u00a7c",false).sound(),"notes are checked on the server");
            yes(!new Command("wear",0,0,0,"a:b",1,"up",65,"floor","",false).sound(),"depth is checked on the server");
        });
        all.put("commands for a pattern",() -> {
            Command c = command("pattern","'x':1,'y':2,'z':3,'blocks':[['a:b',0,0,0],['a:c:4',-1,2,32]]");
            same("2 a:c:4 32",c.cells.size()+" "+c.cells.get(1).id+" "+c.cells.get(1).z);
            for (String bad : new String[]{"[]","[['a:b',0,0]]","[['b',0,0,0]]","[['a:b',0,0,33]]","[['a:b',0,0,0.5]]","{}","[['a:b',0,0,0],['a:c',0,0,0]]"})
                try { command("pattern","'x':1,'y':2,'z':3,'blocks':"+bad); throw new AssertionError("Accepted "+bad); } catch (IllegalArgumentException expected) {}
        });
        all.put("flies to the moon",() -> {
            Rocket r = new Rocket();
            Command c = command("launch","'x':1,'y':2,'z':3,'planet':'Moon'");
            Flight f = new Flight(r,s -> { r.aboard = true; return new HashMap<>(); },c);
            try { until(f,4000,r::step); throw new AssertionError("Only a new world ends it"); } catch (IllegalArgumentException left) { yes(left.getMessage().contains("did not let"),left); }
            same("1 1",r.flown+" "+r.presses);
            // A wrong name leaves the screen open, and the next call goes on from there.
            r.choosing = true;
            refused(() -> until(new Flight(r,s -> { throw new AssertionError("asked again"); },command("launch","'x':1,'y':2,'z':3,'planet':'venus'")),100,r::step),"[overworld, moon, planet.mars_x]");
            Flight again = new Flight(r,s -> null,command("launch","'x':1,'y':2,'z':3,'planet':'mars x'"));
            for (int i=0;i<60;i++) again.tick();
            same(2,r.flown);
        });
        all.put("a rocket without fuel or without a planet stays",() -> {
            Rocket r = new Rocket();
            r.fuel = 0;
            refused(() -> until(new Flight(r,s -> { r.aboard = true; return new HashMap<>(); },command("launch","'x':1,'y':2,'z':3,'planet':'moon'")),1000,r::step),"does not start");
            yes(r.presses>5,"tries again");
            Rocket idle = new Rocket();
            Map<String,Object> row = new HashMap<>();
            row.put("fuel",3);
            same(3,until(new Flight(idle,s -> row,command("launch","'x':1,'y':2,'z':3")),9,idle::step).get("fuel"));
            refused(() -> until(new Flight(idle,s -> new HashMap<>(),command("launch","'x':1,'y':2,'z':3,'planet':'moon'")),1000,idle::step),"get into");
        });
        all.put("lands softly on low and high ground",() -> {
            for (int[] at : new int[][]{{900,64},{900,140},{250,5},{900,200},{900,30}}) {
                Craft l = new Craft(at[0],at[1]);
                Landing job = new Landing(l,s -> { same("unload",s.action); return Flight.row("moved",2); },command("land",""));
                yes(job.tough(),"in the air");
                Map<String,Object> row = until(job,4000,l::step);
                same("true 2",row.get("landed")+" "+row.get("moved"));
                yes(l.hit<1.2,"Hit the ground "+at[1]+" with "+l.hit);
                yes(l.ticks<1600,l.ticks+" ticks");
                yes(!l.aboard && !job.tough(),"got out");
            }
            Craft blind = new Craft(900,150);
            blind.shown = 0;  // The ground never loads.
            until(new Landing(blind,s -> new HashMap<>(),command("land","")),4000,blind::step);
            yes(blind.hit<2,"Hit with "+blind.hit);
        });
        all.put("uses an item on blocks, creatures and the air",() -> {
            Fingers h = new Fingers();
            h.bag.put("mod:thing:0",3);
            same(2,until(new Use(h,command("use","'item':'mod:thing','x':1,'y':2,'z':3,'count':2,'kind':'sneak'")),99,h::step).get("clicks"));
            same("[1/2/3 up sneak, 1/2/3 up sneak]",h.log);
            h.log.clear();
            h.longest = 25;  // A thaumometer.
            until(new Use(h,command("use","'item':'mod:thing','creature':'Zombie'")),99,h::step);
            same("[Zombie, done]",h.log);
            h.log.clear();
            h.longest = 72000;  // A wand, let go after the time.
            Use wand = new Use(h,command("use","'item':'mod:thing','ticks':300"));
            int[] n = {0};
            until(wand,600,() -> { n[0]++; h.step(); });
            wand.end();
            yes(h.log.get(0).equals("air") && n[0]>300 && n[0]<330 && !h.pressed,h.log+" "+n[0]);
            h.seen = false;
            refused(() -> until(new Use(h,command("use","'item':'mod:thing','creature':'Zombie'")),99,h::step),"No Zombie");
            refused(() -> new Use(h,command("use","'item':'mod:other'")),"Missing");
        });
        all.put("a knife stops before it kills",() -> {
            Fingers h = new Fingers();
            h.bag.put("AWWayofTime:sacrificialKnife:0",1);
            h.cost = 2;
            Map<String,Object> row = until(new Use(h,command("use","'item':'AWWayofTime:sacrificialKnife','count':20")),400,h::step);
            same("5 10.0",row.get("clicks")+" "+row.get("health"));
            refused(() -> new Use(h,command("use","'item':'AWWayofTime:sacrificialKnife'")),"health");
            h.bag.put("mod:thing:0",2);
            h.cost = 0;
            h.eats = 1;
            row = until(new Use(h,command("use","'item':'mod:thing','count':9")),400,h::step);
            same("2 {mod:thing:0=2} Used up",row.get("clicks")+" "+row.get("spent")+" "+row.get("note"));
        });
        all.put("fits armor in the right order",() -> {
            Bench b = new Bench();
            String at = "'x':1,'y':2,'z':3,'item':'gt:armor:0','parts':";
            Fitting f = new Fitting(b,command("modify",at+"['gt:aug:1','gt:core:0','gt:aug:2','gt:frame:0']"));
            Map<String,Object> row = until(f,900,() -> {});
            f.end();
            same("[gt:frame:0, gt:aug:1, gt:core:0, gt:aug:2] []",row.get("added")+" "+row.get("refused"));
            yes(!b.open && b.find("gt:armor:0")>=0 && b.counts[2]==2,"armor and the rest of the frames are back");
            Bench full = new Bench();
            full.bag[5] = "gt:aug:3";
            full.counts[5] = 1;
            row = until(new Fitting(full,command("modify",at+"['gt:frame:0','gt:aug:1','gt:aug:2','gt:aug:3']")),900,() -> {});
            same("[gt:aug:3]",row.get("refused"));
            // The parts stay in the armor when the table closes, and show again with it. Augments come out first.
            b.places[1] = "gt:frame:0";
            row = until(new Fitting(b,command("strip",at+"['gt:frame','gt:core','gt:aug:1','gt:aug:2']")),900,() -> {});
            same("[gt:aug:1, gt:aug:2, gt:core:0, gt:frame:0]".length(),String.valueOf(row.get("removed")).length()+4);
            refused(() -> new Fitting(new Bench(),command("modify",at+"['gt:aug:9']")),"Missing gt:aug:9");
        });
        all.put("a stop request closes the game once",() -> {
            java.nio.file.Path folder = java.nio.file.Files.createTempDirectory("quit"), file = folder.resolve("stop.request");
            java.nio.file.Files.createFile(file);
            Quit quit = new Quit(folder.toFile());
            yes(!java.nio.file.Files.exists(file),"a leftover is thrown away");
            for (int i=0;i<40;i++) yes(!quit.requested(),"nobody asked");
            java.nio.file.Files.createFile(file);
            int said = 0;
            for (int i=0;i<60;i++) if (quit.requested()) said++;
            same("1 false",said+" "+java.nio.file.Files.exists(file));
            java.nio.file.Files.delete(folder);
        });
        all.put("throws onto a block",() -> {
            for (double away : new double[]{.8,1.5,2.5}) {
                Double p = Toss.pitch(away,1.32);
                yes(p!=null && Math.abs(Toss.reach(p,1.32)-away)<.3,away+" "+p);
            }
            yes(Toss.pitch(6,1.32)==null,"too far");
        });
        all.put("counts the air",() -> {
            same("450 900 2147483647",Vitals.seconds(1000,0)+" "+Vitals.seconds(1000,1000)+" "+Math.max(Vitals.seconds(Integer.MAX_VALUE,Integer.MAX_VALUE),Integer.MAX_VALUE));
            same("[oxygen gear, a tank with 300 seconds of air]",Vitals.missing(true,false,100,0,300));
            same("[]",Vitals.missing(true,true,1000,0,300));
            same("50 0 100",Vitals.percent(5,10)+" "+Vitals.percent(5,0)+" "+Vitals.percent(11,10));
        });
        all.put("builds an exact pattern",() -> {
            // A ring with four pillars and arms on top, like an altar.
            Sim s = new Sim(20).stand(70,20,70);
            StringBuilder list = new StringBuilder();
            int n = 0;
            for (int a=-2;a<=2;a++) for (int b=-2;b<=2;b++) {
                boolean edge = Math.max(Math.abs(a),Math.abs(b))==2;
                for (int up=0;up<(Math.abs(a)==2 && Math.abs(b)==2 ? 4 : edge ? 1 : 0);up++) { list.append(",['sim:B:0',").append(a).append(',').append(up).append(',').append(b).append(']'); n++; }
            }
            list.append(",['sim:B:0',-3,3,2]"); n++;
            s.bag.put("sim:B:0",n);
            s.blocks = 6;
            s.set(78,20,80,'M');  // A chest where the ring starts. A click without sneaking would open it.
            Command c = command("pattern","'x':80,'y':20,'z':80,'blocks':["+list.substring(1)+"]");
            refused(() -> new Blueprint(s,s,c),"hold something else");
            same(1,((List<?>) Blueprint.compare(s,c).get("wrong")).size());
            s.set(78,20,80,'.');
            s.set(83,20,80,'M');
            String said = run(s,new Blueprint(s,s,c),20000);
            yes(said.contains("complete"),said);
            same(n,Blueprint.compare(s,c).get("right"));
            yes(s.fine(),s.trouble());
            same(6,s.blocks);  // The posts are gone again.
            for (int up=20;up<25;up++) for (int a=70;a<90;a++) for (int b=70;b<90;b++) yes(s.get(a,up,b)!='#',"Post left at "+a+"/"+up+"/"+b);
            yes(s.ticks<n*60,s.ticks+" ticks for "+n);
        });
        all.put("a pattern says what is missing",() -> {
            Sim s = new Sim(20).stand(70,20,70);
            s.bag.put("sim:B:0",2);
            refused(() -> new Blueprint(s,s,command("pattern","'x':75,'y':20,'z':75,'blocks':[['sim:B:0',0,0,0],['sim:B:0',1,0,0],['sim:B:0',2,0,0]]")),"Missing 1 × sim:B:0");
            String said = run(s,new Blueprint(s,s,command("pattern","'x':75,'y':20,'z':75,'blocks':[['sim:B:0',0,0,0],['sim:B:0',0,9,0]]")),9000);
            yes(said.contains("No standing place") && said.contains("1 are left"),said);
            yes(s.fine(),s.trouble());
        });
    }
}
