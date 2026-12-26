package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import static dev.autoplayer.core.Tests.*;

/** Floors, roofs, trees, crops, diving and the lists of what may go. Run by Tests. */
final class BuildTests {
    static Command area(int x,int y,int z,int count,int depth,String side,String kind,String item) {
        return Command.parse("{\"action\":\"platform\",\"session\":\"a\",\"x\":"+x+",\"y\":"+y+",\"z\":"+z+",\"count\":"+count+",\"side\":\""+side+"\",\"kind\":\""+kind+"\""
                +(depth>0 ? ",\"depth\":"+depth : "")+(item.isEmpty() ? "" : ",\"item\":\""+item+"\"")+"}");
    }
    static Lay lay(Sim s,Command c) { return new Lay(s,s,Floor.of(s,c)); }
    static String gaps(Sim s,Command c) { return Json.write(Floor.of(s,c).report()); }
    static void refused(Runnable r,String word) {
        try { r.run(); } catch (IllegalArgumentException why) { yes(why.getMessage().contains(word),why.getMessage()); return; }
        throw new AssertionError("Not refused: "+word);
    }
    static void full(Sim s,int x,int y,int z,int w,int d) {
        for (int a=x;a<x+w;a++) for (int b=z;b<z+d;b++) {
            yes(s.solid(a,y,b),"Hole at "+a+"/"+y+"/"+b);
            for (int up=1;up<=2;up++) yes(!s.solid(a,y+up,b),"Block over the floor at "+a+"/"+(y+up)+"/"+b);
        }
    }

    @SuppressWarnings("unchecked") static String mark(String json) { return Marks.of((Map<String,Object>) Json.parse(json.replace('\'','"'))); }

    static void add(Map<String,Test> all) {
        all.put("area commands",() -> {
            Command c = area(1,20,3,40,16,"up","roof","minecraft:brick_block:0");
            same("40 16 roof minecraft:brick_block:0",c.count+" "+c.depth+" "+c.kind+" "+c.block);
            Command old = Command.parse(WALK.replace("walk","platform").replace("}",",\"count\":9}"));
            same("9 0 floor up ",old.count+" "+old.depth+" "+old.kind+" "+old.side+" "+old.block);
            refuses(WALK.replace("walk","platform").replace("}",",\"count\":9,\"kind\":\"hole\"}"));
            refuses(WALK.replace("walk","platform").replace("}",",\"count\":9,\"depth\":65}"));
            refuses(WALK.replace("walk","harvest").replace("}",",\"count\":9,\"depth\":5}"));
            same("minecraft:sapling:2",Command.parse(WALK.replace("walk","harvest").replace("}",",\"count\":9,\"item\":\"minecraft:sapling:2\"}")).block);
            same(8,Command.parse(WALK.replace("walk","pour").replace("}",",\"side\":\"up\",\"item\":\"minecraft:bucket\",\"count\":8}")).count);
            same("seal",Command.parse("{\"action\":\"seal\",\"session\":\"a\"}").action);
        });
        all.put("lays a raised floor over dips and water",() -> {
            for (int corner=0;corner<4;corner++) {
                Sim s = new Sim(20);
                s.box(74,16,74,78,19,80,'.');
                s.box(80,18,82,84,19,86,'w');
                s.stand(corner%2==0 ? 66 : 92,20,corner<2 ? 66 : 92);
                s.blocks = 300;
                Command c = area(70,20,70,16,0,"up","floor","");
                same("{\"missing\":256,\"above\":0}",gaps(s,c));
                same("Platform finished",run(s,lay(s,c),9000));
                yes(s.fine(),s.trouble());
                full(s,70,20,70,16,16);
                same("{\"missing\":0,\"above\":0}",gaps(s,c));
                same("256 corner "+corner,s.placed+" corner "+corner);  // Not one block wasted.
                yes(s.ticks<256*6+400,"Took "+s.ticks+" ticks for 256");
            }
        });
        all.put("clears trees and hills off the floor first",() -> {
            Sim s = new Sim(20).stand(68,20,75);
            s.box(74,20,74,74,24,74,'t');
            s.box(73,23,73,75,25,75,'L');
            s.set(74,23,74,'t');
            s.box(78,20,70,80,22,72,'#');
            s.blocks = 200;
            Command c = area(70,20,70,11,0,"up","floor","");
            same("Platform finished",run(s,lay(s,c),9000));
            yes(s.fine(),s.trouble());
            full(s,70,20,70,11,11);
            for (int up=21;up<=26;up++) yes(!s.solid(74,up,74),"Tree left at "+up);
        });
        all.put("a long hall floor in rows",() -> {
            Sim s = new Sim(20).stand(20,20,20);
            s.blocks = 64*20;
            same("Platform finished",run(s,lay(s,area(22,20,22,64,20,"up","floor","")),20000));
            yes(s.fine(),s.trouble());
            full(s,22,20,22,64,20);
            yes(s.ticks<64*20*6,"Took "+s.ticks);
        });
        all.put("a floor stops when the bag is empty and goes on later",() -> {
            Sim s = new Sim(20).stand(68,20,68);
            s.blocks = 50;
            Command c = area(70,20,70,10,0,"up","floor","");
            same("Platform needs 50 more blocks",run(s,lay(s,c),5000));
            s.blocks = 60;
            same("Platform finished",run(s,lay(s,c),5000));
            full(s,70,20,70,10,10);
            yes(s.fine(),s.trouble());
            same(10,s.blocks);
        });
        all.put("bridge strip over water, soil and a chosen block",() -> {
            Sim s = new Sim(20).stand(60,20,60);
            s.box(64,10,0,84,19,159,'w');
            s.blocks = 80;
            Command c = area(64,20,60,30,0,"east","floor","");
            same(21,((Number) Floor.of(s,c).report().get("land")).intValue());
            same("Platform finished",run(s,lay(s,area(64,20,60,21,0,"east","floor","")),4000));
            full(s,64,20,60,21,2);
            reaches(s,90,20,60,false,false);
            s = new Sim(20).stand(60,20,60);
            s.bag.put("minecraft:dirt:0",70);
            s.blocks = 5;
            same("Platform finished",run(s,lay(s,area(62,20,60,8,0,"down","floor","")),4000));
            yes(s.soil(62,20,60) && s.soil(69,20,67),"soil");
            same(5,s.blocks);
            s = new Sim(20).stand(60,20,60);
            s.bag.put("minecraft:brick_block:0",70);
            same("Platform finished",run(s,lay(s,area(62,20,60,8,0,"up","floor","minecraft:brick_block:0")),4000));
            same('B',s.get(65,20,63));
            yes(s.fine(),s.trouble());
        });
        all.put("never builds over a building or beside open water",() -> {
            Sim s = new Sim(20).stand(68,20,68);
            s.blocks = 200;
            s.set(75,21,75,'m');
            refused(() -> lay(s,area(70,20,70,10,0,"up","floor","")),"Something is built");
            s.set(75,21,75,'w');
            refused(() -> lay(s,area(70,20,70,10,0,"up","floor","")),"Water or lava");
            s.set(75,21,75,'.');
            s.box(74,20,74,78,22,74,'t');  // A log cabin.
            refused(() -> lay(s,area(70,20,70,10,0,"up","floor","")),"Logs without leaves");
            s.box(74,20,74,78,22,74,'.');
            s.view = 5;
            refused(() -> lay(s,area(70,20,70,10,0,"up","floor","")),"not loaded");
            s.view = 1000;
            // A chest at the edge is no block to click on.
            s.set(69,20,74,'M');
            same("Platform finished",run(s,lay(s,area(70,20,70,10,0,"up","floor","")),4000));
            yes(s.fine(),s.trouble());
        });
        all.put("a roof over a hall, up and down again",() -> {
            for (int round=0;round<3;round++) {
                Sim s = new Sim(20).stand(80,20,80);
                s.box(74,20,74,76,22,76,'M');          // Machines under it stay.
                s.box(70,20,70,70,26,70,'m');          // A post that ends below the roof.
                if (round==1) s.box(84,20,66,84,27,66,'m');  // A chimney through it, and one round with brick.
                s.blocks = round==2 ? 20 : 500;
                String item = round==2 ? "minecraft:brick_block:0" : "";
                if (round==2) s.bag.put(item,500);
                Command c = area(66,27,64,24,18,"up","roof",item);
                same("Roof finished",run(s,lay(s,c),20000));
                yes(s.fine(),s.trouble());
                for (int a=66;a<90;a++) for (int b=64;b<82;b++) yes(s.solid(a,27,b),"Hole in the roof at "+a+"/"+b);
                same(20,s.feet()[1]);
                same("{\"missing\":0,\"above\":0}",gaps(s,c));
                // Nothing is left of the pillar.
                for (int a=64;a<92;a++) for (int b=62;b<84;b++) if (a<66 || a>=90 || b<64 || b>=82) for (int y=20;y<30;y++) yes(!s.solid(a,y,b),"Pillar left at "+a+"/"+y+"/"+b);
                yes(s.ticks<24*18*6+1200,"Took "+s.ticks);
            }
        });
        all.put("a roof without enough blocks comes down first",() -> {
            Sim s = new Sim(20).stand(80,20,80);
            s.blocks = 5;
            String said = run(s,lay(s,area(82,28,80,8,0,"up","roof","")),4000);
            yes(said.startsWith("Need ") && said.contains("way up"),said);
            s.blocks = 40;
            Command c = area(82,28,80,8,0,"up","roof","");
            said = run(s,lay(s,c),6000);
            yes(said.startsWith("Roof needs"),said);
            same(20,s.feet()[1]);
            s.blocks += 60;
            same("Roof finished",run(s,lay(s,c),6000));
            same(20,s.feet()[1]);
            yes(s.fine(),s.trouble());
        });
        all.put("a roof that was stopped halfway ends on the ground too",() -> {
            Sim s = new Sim(20).stand(80,20,80);
            s.blocks = 200;
            Command c = area(82,28,80,9,0,"up","roof","");
            Lay first = lay(s,c);
            for (int i=0;i<300;i++) { first.tick(); s.step(); }
            same(29,s.feet()[1]);
            s.keys(false,false,true);
            s.rest();
            for (int i=0;i<20;i++) s.step();
            same("Roof finished",run(s,lay(s,c),6000));
            same(20,s.feet()[1]);
            yes(s.fine(),s.trouble());
        });
        all.put("random ground under a floor",() -> {
            for (int seed=0;seed<30;seed++) {
                Random dice = new Random(seed);
                Sim s = new Sim(20);
                for (int i=0;i<14;i++) {
                    int a = 62+dice.nextInt(24), b = 62+dice.nextInt(24), w = 1+dice.nextInt(5), h = 1+dice.nextInt(4);
                    char k = "#..wtl".charAt(dice.nextInt(6));
                    if (k=='t') {  // A tree with its crown.
                        s.box(a-1,20+h,b-1,a+1,21+h,b+1,'L');
                        s.box(a,20,b,a,20+h,b,'t');
                    } else if (k=='#') s.box(a,20,b,a+w,19+h,b+w,k);
                    else s.box(a,20-h,b,a+w,19,b+w,k);
                }
                s.box(56,20,56,58,26,58,'.');
                s.box(56,19,56,58,19,58,'#');
                s.stand(57,20,57);
                s.blocks = 600;
                int w = 5+dice.nextInt(16), d = 5+dice.nextInt(16);
                Command c = area(64,20,64,w,d,"up","floor","");
                String said = run(s,lay(s,c),30000);
                yes(s.fine(),"Seed "+seed+" "+s.trouble());
                same("Seed "+seed+" Platform finished","Seed "+seed+" "+said);
                full(s,64,20,64,w,d);
            }
        });
        all.put("tree farm: finds spots, cuts, plants again",() -> {
            Sim s = new Sim(20).stand(80,20,80);
            s.box(60,19,60,100,19,100,'d');
            for (int i=0;i<4;i++) {
                int a = 84+5*i, b = 84;
                s.box(a-1,23,b-1,a+1,26,b+1,'L');
                s.box(a,20,b,a,25,b,'t');
            }
            s.box(70,20,90,74,22,90,'t');  // A log wall is no tree.
            s.set(66,20,66,'M');
            Map<String,Object> seen = Grove.look(s,84,20,84,5);
            same("{\"minecraft:log:0\":"+(3*6+9)+"}",Json.write(seen.get("logs")));
            List<?> spots = (List<?>) seen.get("spots");
            same(5,spots.size());
            for (Object o : spots) {
                int[] p = (int[]) ((Map<?,?>) o).get("pos");
                yes(s.soil(p[0],19,p[2]) && Math.hypot(p[0]-66,p[2]-66)>5,Arrays.toString(p));
                for (int i=0;i<4;i++) yes(Math.hypot(p[0]-84-5*i,p[2]-84)>=4,"Too close "+Arrays.toString(p));
            }
            s.bag.put("minecraft:sapling:0",3);
            s.blocks = 10;
            String said = run(s,new Harvest(s,s,88,20,84,16,""),20000);
            same("Harvested 4 trees and 0 crops. Planted 3",said);
            same(24,s.bag.get("log"));
            same('t',s.get(72,21,90));
            same(20,s.feet()[1]);
            yes(s.fine(),s.trouble());
        });
        all.put("harvests crops without stepping on them",() -> {
            Sim s = new Sim(20).stand(70,20,70);
            int ripe = 0, sticks = 0;
            Random dice = new Random(2);
            for (int a=74;a<82;a++) for (int b=74;b<82;b++) if (b!=77 && b!=78) {
                s.set(a,19,b,'a');
                char k = "erER".charAt(dice.nextInt(4));
                s.set(a,20,b,k);
                if (k=='r') ripe++;
                if (k=='R') sticks++;
            }
            String said = run(s,new Harvest(s,s,78,20,78,8,""),20000);
            same("Harvested 0 trees and "+(ripe+sticks)+" crops. Planted "+ripe,said);
            same(sticks,s.bag.get("crop"));
            for (int a=74;a<82;a++) for (int b=74;b<82;b++) if (b!=77 && b!=78) yes("eE".indexOf(s.get(a,20,b))>=0,"Left "+s.get(a,20,b));
            yes(s.fine(),s.trouble());
        });
        all.put("dives to a grave and comes back",() -> {
            Sim s = new Sim(30).stand(60,30,60);
            s.box(62,22,50,90,29,70,'w');
            s.set(70,22,60,'G');
            Dive dive = new Dive(s,s,new int[]{60,30,60},71,23,60);
            same("Grave recovered",run(s,dive,3000));
            same("[60, 30, 60]",Arrays.toString(s.feet()));
            same(5,s.bag.get("lost"));
            yes(s.fine(),s.trouble());
            String said = run(s,new Dive(s,s,new int[]{60,30,60},75,23,60),3000);
            yes(said.startsWith("No grave at"),said);
            // Too far under a ceiling: it does not even try to drown.
            s.box(61,29,49,120,29,71,'m');
            s.box(62,22,50,120,28,70,'w');
            s.box(61,24,60,61,29,60,'w');
            s.set(115,22,60,'G');
            s.stand(60,30,60);
            refused(() -> new Dive(s,s,new int[]{60,30,60},115,22,60),"Too far");
            s.set(100,22,60,'G');
            said = run(s,new Dive(s,s,new int[]{60,30,60},100,22,60),4000);
            yes(said.startsWith("No open way"),said);
            yes(s.fine(),s.trouble());
        });
        all.put("a grave that does not open in time",() -> {
            Sim s = new Sim(30).stand(60,30,60);
            s.box(62,22,50,90,29,70,'w');
            s.set(76,22,60,'G');
            s.tough = 9999;  // No shovel.
            same("The grave did not open in time",run(s,new Dive(s,s,new int[]{60,30,60},76,23,60),3000));
            same("[60, 30, 60]",Arrays.toString(s.feet()));
            yes(s.fine(),s.trouble());
        });
        all.put("a block needs a face in reach and in sight",() -> {
            Sim s = new Sim(20);
            Aim.Holds any = s::solid;
            same(4,Aim.side(s,any,60.5,20,60.5,62,20,60));
            same(-1,Aim.side(s,any,60.5,20,60.5,65,20,60));   // Too far.
            same(-1,Aim.side(s,any,60.5,20,60.5,60,20,60));   // In the own body.
            same(-1,Aim.side(s,any,60.5,20,60.5,62,21,60));   // Nothing to put it against.
            s.box(61,20,59,61,22,61,'m');
            same(-1,Aim.side(s,any,60.5,20,60.5,62,20,60));   // Behind a wall.
        });
        all.put("scoops clay from a lake with breaths in between",() -> {
            Sim s = new Sim(30).stand(60,30,60);
            s.box(62,24,50,90,29,70,'w');
            s.box(66,23,56,74,23,64,'c');
            s.set(66,22,60,'l');  // Under the nearest clay.
            List<String> log = new ArrayList<>();
            Pilot pilot = new Pilot(log::add);
            pilot.begin(new Command("scoop","a",0,0,0,"minecraft:clay",12,"up"),s,s);
            for (int i=0;i<9000 && pilot.active();i++) { pilot.tick(s,s); s.step(); }
            same("Scooped 12 from the water",log.get(log.size()-1));
            same(12,s.bag.get("clay"));
            yes(!log.contains("Low air"),log);
            yes(s.fine(),s.trouble());
        });
        all.put("closes off lava in reach",() -> {
            Sim s = new Sim(20).stand(60,20,60);
            s.box(62,19,58,64,19,62,'l');
            s.blocks = 30;
            String said = run(s,new Seal(s,s),1000);
            yes(said.startsWith("Closed off "),said);
            for (int b=58;b<=62;b++) yes(s.get(62,19,b)=='#',"Lava left at "+b);
            yes(s.fine(),s.trouble());
            refused(() -> new Seal(s.stand(100,20,100),s),"No lava");
        });
        all.put("portal ground",() -> {
            Sim s = new Sim(20).stand(80,20,80);
            s.box(80,20,79,80,20,79,'#');
            Map<String,Object> found = Grove.gate(s,80,20,80);
            int[] at = (int[]) found.get("stand"), corner = (int[]) found.get("corner"), cast = (int[]) found.get("cast");
            int right = Arrays.asList("north","south","west","east").indexOf(found.get("right"));
            int fx = cast[0]-at[0], fz = cast[2]-at[2];
            same(1,Math.abs(fx)+Math.abs(fz));
    
            same(-fz+"/"+fx,World.DX[right]+"/"+World.DZ[right]);  // Clockwise from the way it looks.
            for (int i=0;i<4;i++) for (int up=0;up<5;up++) yes(!s.solid(corner[0]+i*World.DX[right],20+up,corner[2]+i*World.DZ[right]),"Frame is blocked");
        });
        all.put("what may be destroyed",() -> {
            List<String> none = Collections.emptyList();
            Set<String> extra = Junk.list("minecraft:flint:0, bad name ,minecraft:coal,IC2:itemDust:32767");
            same("[minecraft:flint:0]",extra);
            for (String id : new String[]{"minecraft:cobblestone","minecraft:cobblestone:0","gregtech:gt.blockstones:9","minecraft:flint:0"}) yes(Junk.disposable(id,none,extra),id);
            for (String id : new String[]{"minecraft:diamond:0","minecraft:stone:5","gregtech:gt.blockstones:3","gregtech:gt.metaitem.01:11308","minecraft:coal:0","gregtech:gt.blockores:35"}) yes(!Junk.disposable(id,none,extra),id);
            yes(Junk.disposable("gregtech:gt.metaitem.01:2299",Arrays.asList("dustStone"),extra),"stone dust");
            yes(!Junk.disposable("gregtech:gt.metaitem.01:2032",Arrays.asList("dustIron"),extra),"iron dust");
            yes(!Junk.disposable("a:b:0",Arrays.asList("dustStone","circuitBasic"),extra),"two names");
            yes(Junk.machine("gregtech:gt.blockmachines:679") && Junk.movable("minecraft:chest") && !Junk.movable("minecraft:diamond_block:0") && !Junk.machine("gregtech:gt.blockmachines:"),"parts");
        });
        all.put("items that differ only by NBT",() -> {
            String iron = "{'GT.ToolStats':{'PrimaryMaterial':'Iron','MaxDamage':'25600L','Mode':'0b'},'ench':[{'id':'32s','lvl':'1s'},{'id':'34s','lvl':'2s'}]}";
            String a = mark(iron);
            yes(a.matches("\\{[0-9a-f]{10}\\}"),a);
            // Another order of keys and some wear change nothing.
            same(a,mark("{'ench':[{'lvl':'1s','id':'32s'},{'id':'34s','lvl':'2s'}],'GT.ItemCharge':'900L','GT.ToolStats':{'Damage':'50L','Mode':'2b','MaxDamage':'25600L','PrimaryMaterial':'Iron'}}"));
            yes(!a.equals(mark(iron.replace("Iron","Diamond"))),"material");
            yes(!a.equals(mark(iron.replace("'32s'","'33s'"))),"list");
            yes(!mark("{'Damage':'1s'}").equals(mark("{'Damage':'2s'}")),"Damage counts elsewhere");
            same("",mark("{}"));
            same("",mark("{'charge':'100.0d'}"));
            same("",Marks.of(null));
            String[] x = {"m:a:0",""}, y = {"m:a:0","{11}"}, z = {"m:b:0","{11}"};
            same("{\"items\":[\"m:a:0\"],\"count\":2}",Json.write(Marks.part(Arrays.asList(x,x),2)));
            same("{\"items\":[\"m:a:0\",\"m:b:0\"],\"count\":1,\"nbt\":\"{11}\"}",Json.write(Marks.part(Arrays.asList(y,z,y),1)));
            same("{\"items\":[\"m:a:0\",\"m:a:0\"],\"count\":1,\"nbts\":[\"\",\"{11}\"]}",Json.write(Marks.part(Arrays.asList(x,y),1)));
            List<String> none = Collections.emptyList();
            same("{\"name\":\"Dirt\"}",Json.write(Marks.about("Dirt",none,"",64,"",0)));
            same("{\"name\":\"Saw\",\"ore\":[\"craftingToolSaw\"],\"material\":\"Diamond\",\"max\":1,\"keeps\":\"g:t:10{ab}\",\"uses\":128}",
                    Json.write(Marks.about("Saw",Arrays.asList("craftingToolSaw"),"Diamond",1,"g:t:10{ab}",128)));
        });
        all.put("maintenance and hotbar",() -> {
            List<String> all6 = Upkeep.TOOLS;
            Upkeep u = new Upkeep(Arrays.asList("wrench","crowbar"),all6,true);
            same("[wrench, crowbar] false []",u.use+" "+u.tape+" "+u.missing);
            u = new Upkeep(Arrays.asList("wrench","crowbar"),Arrays.asList("wrench"),false);
            same("[wrench] false [crowbar] 1",u.use+" "+u.tape+" "+u.missing+" "+u.left());
            u = new Upkeep(Arrays.asList("wrench","crowbar"),Arrays.asList("wrench"),true);
            same("[] true [] 0",u.use+" "+u.tape+" "+u.missing+" "+u.left());
            u = new Upkeep(Collections.<String>emptyList(),all6,true);
            same("[] false []",u.use+" "+u.tape+" "+u.missing);
            Loadout.Tool[] bag = new Loadout.Tool[36];
            bag[0] = new Loadout.Tool("axe",0,0,6,false,false);
            bag[4] = new Loadout.Tool("ladder",0,0,0,false,true);
            bag[1] = new Loadout.Tool("hammer",5,0,0,true,false);
            bag[20] = new Loadout.Tool("iron pick",6,0,0,false,false);
            bag[21] = new Loadout.Tool("steel pick",8,0,0,false,false);
            bag[30] = new Loadout.Tool("shovel",0,6,0,false,false);
            Loadout l = new Loadout(bag);
            Loadout.Tool[] now = bag.clone();
            for (int[] s : l.swaps) { Loadout.Tool t = now[s[0]]; now[s[0]] = now[s[1]]; now[s[1]] = t; }
            String row = "";
            for (int i=0;i<6;i++) row += (now[i]==null ? "-" : now[i].name)+",";
            same("hammer,steel pick,shovel,ladder,axe,iron pick,",row);
            same(new HashSet<>(Arrays.asList(bag)).size(),new HashSet<>(Arrays.asList(now)).size());
            refused(() -> new Loadout(new Loadout.Tool[36]),"No digging tools");
        });
    }
}
