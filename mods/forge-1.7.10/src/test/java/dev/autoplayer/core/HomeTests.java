package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import static dev.autoplayer.core.BuildTests.refused;
import static dev.autoplayer.core.Tests.*;

/** Quests, loot bags, bonsais, eating and cooking. Run by Tests. */
final class HomeTests {
    static final String ID = "00000000-0000-0000-0000-00000000000";

    /** A server that answers three ticks later. */
    static final class Book implements Claim.Book {
        final Map<String,Claim.Quest> quests = new LinkedHashMap<>();
        final Map<String,Integer> bag = new TreeMap<>();
        final List<String> sent = new ArrayList<>();
        final List<String> ready = new ArrayList<>();
        final List<Object[]> late = new ArrayList<>();
        int free = 20, now;
        boolean deaf;
        Claim.Quest quest(int n,boolean open,boolean done) {
            Claim.Quest q = new Claim.Quest(ID+n,"Quest "+n);
            q.open = open;
            q.done = done;
            q.slots = 1;
            quests.put(q.id,q);
            return q;
        }
        public List<Claim.Quest> all() { return new ArrayList<>(quests.values()); }
        public Claim.Quest one(String id) { return quests.get(id); }
        private void later(Runnable r) { if (!deaf) late.add(new Object[]{now+3,r}); }
        private static String tail(Collection<String> ids) { StringBuilder s = new StringBuilder(); for (String id : ids) s.append(id.charAt(id.length()-1)); return s.toString(); }
        public void detect(Collection<String> ids) {
            sent.add("detect "+tail(ids));
            for (String id : new ArrayList<>(ids)) later(() -> { if (ready.contains(id)) { quests.get(id).done = true; if (quests.get(id).eats) bag.merge("tofu",-4,Integer::sum); } });
        }
        public void tick(String id,int task) { sent.add("tick "+id.charAt(id.length()-1)+" "+task); ready.add(id); }
        public void choose(String id,int reward,int option) { sent.add("choose "+id.charAt(id.length()-1)+" "+reward+" "+option); }
        public void claim(Collection<String> ids) {
            sent.add("claim "+tail(ids));
            for (String id : new ArrayList<>(ids)) later(() -> { quests.get(id).claimed = true; bag.merge("coin",2,Integer::sum); });
        }
        public Map<String,Integer> bag() { return new TreeMap<>(bag); }
        public int free() { return free; }
        void step() {
            now++;
            for (Object[] l : new ArrayList<>(late)) if ((Integer) l[0]<=now) { late.remove(l); ((Runnable) l[1]).run(); }
        }
        Map<String,Object> run(Claim c) {
            for (int i=0;i<300;i++) { Map<String,Object> row = c.tick(); if (row!=null) return row; step(); }
            throw new AssertionError("No answer");
        }
        Map<String,Object> run(String id,int pick,boolean hand) { return run(new Claim(this,id,pick,hand)); }
    }
    static Kitchen.Part part(String... ids) {
        Map<String,Boolean> any = new LinkedHashMap<>();
        for (String id : ids) any.put(id.replace("!",""),id.endsWith("!"));
        return new Kitchen.Part(any);
    }
    static Kitchen.Recipe recipe(String id,String out,int gives,Kitchen.Part... parts) { return new Kitchen.Recipe(id,out,gives,id.startsWith("oven"),Arrays.asList(parts)); }
    static Map<String,Integer> stock(Object... all) {
        Map<String,Integer> s = new HashMap<>();
        for (int i=0;i<all.length;i+=2) s.put((String) all[i],(Integer) all[i+1]);
        return s;
    }
    static Meal.Food food(String id,int now,int full,int eaten) { return new Meal.Food(id,now,full,eaten); }
    static Sim field(int r) {
        Sim s = new Sim(30).stand(80-r-1,30,80);
        s.box(80-r-2,29,80-r-2,80+r+2,29,80+r+2,'d');
        s.box(80-r-2,28,80-r-2,80+r+2,28,80+r+2,'d');
        return s;
    }
    static String plan(Kitchen.Plan p) {
        StringBuilder text = new StringBuilder(p.portions+":");
        for (Kitchen.Step s : p.steps) text.append(' ').append(s.recipe.id).append('x').append(s.times);
        return text+" "+new TreeMap<>(p.uses)+" "+p.tools;
    }

    static void add(Map<String,Test> all) {
        all.put("takes plain rewards and lists the rest",() -> {
            Book b = new Book();
            b.quest(1,true,true);
            b.quest(2,true,false);
            b.ready.add(ID+2);
            b.quest(3,true,true).choices.add(new Claim.Choice(4,Arrays.asList("1 × Pump","8 × Coke")));
            b.quest(4,true,false).eats = true;
            b.ready.add(ID+4);
            b.quest(5,false,false);
            b.quest(6,true,true).claimed = true;
            Map<String,Object> row = b.run("",-1,false);
            same("[detect 2, claim 12]",b.sent);  // Never asks about a quest that takes items away.
            same("{coin=4}",row.get("gained"));
            same("[Quest 3]",row.get("choices"));
            same("[{quest="+ID+"3, name=Quest 3, options=[1 × Pump, 8 × Coke]}]",row.get("picks"));
            same("2 2 0 4 ["+ID+"4]",row.get("asked")+" "+row.get("claimed")+" "+row.get("waiting")+" "+row.get("completed")+" "+row.get("open"));
        });
        all.put("a reward with a choice needs a pick",() -> {
            Book b = new Book();
            b.quest(3,true,true).choices.add(new Claim.Choice(4,Arrays.asList("1 × Pump","8 × Coke")));
            refused(() -> b.run(ID+3,-1,false),"0 = 1 × Pump, 1 = 8 × Coke");
            refused(() -> b.run(ID+3,2,false),"Name a pick");
            refused(() -> b.run("",1,false),"Name the quest");
            refused(() -> b.run(ID+9,1,false),"No quest");
            yes(b.sent.isEmpty(),b.sent);
            Map<String,Object> row = b.run(ID+3,1,false);
            same("[choose 3 4 1, claim 3]",b.sent);
            same("8 × Coke 1 {coin=2}",row.get("picked")+" "+row.get("claimed")+" "+row.get("gained"));
            refused(() -> b.run(ID+3,1,false),"taken already");
            b.quest(4,true,true);
            refused(() -> b.run(ID+4,0,false),"no choice");
        });
        all.put("hands items in only by name",() -> {
            Book b = new Book();
            b.bag.put("tofu",6);
            b.quest(1,true,false).eats = true;
            b.ready.add(ID+1);
            refused(() -> b.run(ID+1,-1,false),"submit");
            Map<String,Object> row = b.run(ID+1,-1,true);
            same("true {tofu=4}",row.get("completed")+" "+row.get("handed"));
            b.quest(2,true,false).boxes.add(7);
            same(true,b.run(ID+2,-1,true).get("completed"));
            same("[detect 1, tick 2 7, detect 2]",b.sent);
            b.quest(3,false,false);
            refused(() -> b.run(ID+3,-1,true),"locked");
            refused(() -> b.run(ID+1,-1,true),"finished already");
            b.quest(4,true,false);
            same(false,b.run(ID+4,-1,true).get("completed"));
        });
        all.put("a full bag or a silent server is reported",() -> {
            Book b = new Book();
            b.free = Gain.SPARE+1;
            b.quest(1,true,true);
            b.quest(2,true,true);
            Map<String,Object> row = b.run("",-1,false);
            same("1 1 1",row.get("asked")+" "+row.get("claimed")+" "+row.get("waiting"));
            b.free = Gain.SPARE;
            refused(() -> b.run(ID+2,-1,false),"free slots");
            b.free = 9;
            b.deaf = true;
            row = b.run("",-1,false);
            same("1 0 {}",row.get("asked")+" "+row.get("claimed")+" "+row.get("gained"));
        });
        all.put("loot bags by name",() -> {
            yes(Gain.bag("enhancedlootbags:lootbag:12") && Gain.bag("Thaumcraft:ItemLootBag:2"),"a bag");
            yes(!Gain.bag("minecraft:chest:0") && !Gain.bag("Thaumcraft:blockLootCrate:0"),"no bag");
            same("8 12",Gain.room("enhancedlootbags:lootbag:12")+" "+Gain.room("Thaumcraft:ItemLootBag:2"));
            same("{a=2, c=1}",Gain.of(stock("a",1,"b",5),stock("a",3,"b",4,"c",1)));
        });
        all.put("commands for quests, food and bonsais",() -> {
            Command c = Command.parse("{\"action\":\"claim\",\"session\":\"a\"}");
            same(" 0",c.block+" "+c.count);
            c = Command.parse("{\"action\":\"claim\",\"session\":\"a\",\"quest\":\""+ID+"3\",\"pick\":0}");
            same(ID+"3 1",c.block+" "+c.count);
            Command.parse("{\"action\":\"submit\",\"session\":\"a\",\"quest\":\""+ID+"3\"}");
            yes(Command.parse("{\"action\":\"cook\",\"session\":\"a\",\"count\":4,\"item\":\"minecraft:bread\",\"x\":1,\"y\":2,\"z\":3}").sound(),"cook");
            yes(Command.parse("{\"action\":\"loot\",\"session\":\"a\",\"count\":4}").sound(),"loot");
            yes(Command.parse("{\"action\":\"menu\",\"session\":\"a\"}").sound(),"menu");
            Command.parse("{\"action\":\"eat\",\"session\":\"a\",\"item\":\"minecraft:bread\"}");
            Command.parse("{\"action\":\"bonsai\",\"session\":\"a\",\"x\":1,\"y\":2,\"z\":3,\"count\":5,\"side\":\"east\"}");
            refuses("{\"action\":\"submit\",\"session\":\"a\"}");
            refuses("{\"action\":\"claim\",\"session\":\"a\",\"quest\":\"minecraft:bread\"}");
            refuses("{\"action\":\"claim\",\"session\":\"a\",\"quest\":\""+ID+"3\",\"pick\":-1}");
            refuses("{\"action\":\"cook\",\"session\":\"a\",\"count\":4,\"x\":1}");
            refuses("{\"action\":\"cook\",\"session\":\"a\",\"count\":4,\"x\":1,\"z\":1}");
            refuses("{\"action\":\"loot\",\"session\":\"a\",\"count\":0}");
        });
        all.put("plants a bonsai field with its output",() -> {
            Sim s = field(5);
            s.bag.putAll(stock(Bonsai.STICKS,120,"minecraft:sapling:0",120,Bonsai.HOPPER,6,Bonsai.CHEST,1,Junk.MACHINES+28001,1));
            String said = run(s,new Bonsai(s,s,80,30,80,5,"east",""),30000);
            yes(said.contains("Planted 110") && said.contains("full") && said.contains("86 / 29 / 80"),said);
            yes(s.fine(),s.trouble());
            for (int a=75;a<=85;a++) for (int c=75;c<=85;c++) same(c==80 ? 0 : 2,s.sticks(a,30,c));
            for (int k=0;k<=5;k++) same("minecraft:hopper:0 3",s.name(80+k,29,80)+" "+s.leads.get((80+k)+"/29/80"));
            yes(s.machine(86,29,80) && s.machine(80,30,80),"chest and manager");
            same("10 10",s.held(Bonsai.STICKS)+" "+s.held("minecraft:sapling:0"));
            refused(() -> new Bonsai(s,s,80,30,80,5,"east",""),"planted already");
        });
        all.put("goes on with a field that ran out of saplings",() -> {
            Sim s = field(3);
            s.bag.putAll(stock(Bonsai.STICKS,64,"minecraft:sapling:0",10));
            String said = run(s,new Bonsai(s,s,80,30,80,3,"north",""),20000);
            yes(said.contains("No saplings") && said.contains("Planted 10") && said.contains("32 cells") && said.contains("manager is missing") && said.contains("No output"),said);
            s.bag.put("minecraft:sapling:0",40);
            said = run(s,new Bonsai(s,s,80,30,80,3,"north",""),20000);
            yes(said.contains("Planted 32") && said.contains("full"),said);
            yes(s.fine(),s.trouble());
        });
        all.put("refuses a field that cannot work",() -> {
            Sim s = field(5);
            refused(() -> new Bonsai(s,s,80,30,80,5,"east",""),"No sapling");
            s.bag.putAll(stock(Bonsai.STICKS,120,"minecraft:sapling:0",120,Junk.MACHINES+28001,1));
            refused(() -> new Bonsai(s,s,80,30,80,7,"east",""),"reaches only 5");
            refused(() -> new Bonsai(s,s,80,30,80,5,"up",""),"north, south, west or east");
            s.set(77,29,77,'#');
            s.set(78,30,78,'#');
            refused(() -> new Bonsai(s,s,80,30,80,5,"east",""),"2 cells");
        });
        all.put("chooses food with variety",() -> {
            List<Meal.Food> bag = Arrays.asList(food("a:bread:0",5,5,3),food("a:soup:0",4,4,0),food("a:stew:0",3,8,5),food("minecraft:rotten_flesh:0",4,4,0),
                    food("harvestcraft:rainbowcurryItem:0",14,14,0));
            List<String> none = Collections.emptyList();
            same("a:soup:0",Meal.pick(bag,13,"",none).id);
            same("a:bread:0",Meal.pick(bag,13,"",Arrays.asList("a:soup:0")).id);
            same("a:stew:0",Meal.pick(bag,13,"",Arrays.asList("a:soup:0","a:bread:0")).id);
            yes(Meal.pick(bag,13,"",Arrays.asList("a:soup:0","a:bread:0","a:stew:0"))==null,"a dish for the axe");
            same("harvestcraft:rainbowcurryItem:0",Meal.pick(bag,5,"",Arrays.asList("a:soup:0","a:bread:0","a:stew:0")).id);
            same("harvestcraft:rainbowcurryItem:0",Meal.pick(bag,13,"harvestcraft:rainbowcurryItem",none).id);
            yes(Meal.pick(bag,20,"",none)==null && Meal.pick(bag,18,"",none)==null,"no waste");
        });
        all.put("eats different things until full",() -> {
            Sim s = new Sim(30).stand(80,30,80);
            s.hunger = 6;
            s.meals.put("a:bread:0",new int[]{5});
            s.meals.put("a:soup:0",new int[]{4});
            s.bag.putAll(stock("a:bread:0",5,"a:soup:0",5));
            String said = run(s,new Eat(s,""),3000);
            yes(said.startsWith("Ate") && s.hunger>=15 && s.eaten.size()==3 && s.eaten.contains("a:soup:0") && s.eaten.contains("a:bread:0"),said+s.eaten);
            yes(s.fine(),s.trouble());
            int n = s.eaten.size();
            s.hunger = 12;
            run(s,new Eat(s,"a:soup"),3000);
            same(n+1,s.eaten.size());  // A named food is eaten once.
            refused(() -> new Eat(s,"a:cake"),"Cannot eat");
            s.bag.clear();
            refused(() -> new Eat(s,""),"Nothing fit");
            s.hunger = 20;
            refused(() -> new Eat(s,""),"Not hungry");
        });
        all.put("the healing axe comes before food",() -> {
            Sim s = new Sim(30).stand(80,30,80);
            s.hunger = 10;
            s.meals.put("a:bread:0",new int[]{5});
            s.bag.putAll(stock("a:bread:0",5,Meal.AXE,1));
            String said = run(s,new Eat(s,""),3000);
            same("Fed by the healing axe. Hunger 20",said);
            yes(s.eaten.isEmpty(),s.eaten);
        });
        all.put("a job waits for a meal and goes on",() -> {
            Sim s = new Sim(30).stand(60,30,80);
            s.hunger = 13;
            s.meals.put("a:bread:0",new int[]{5});
            s.bag.put("a:bread:0",5);
            List<String> log = new ArrayList<>();
            Pilot pilot = new Pilot(log::add);
            pilot.begin(Command.parse("{\"action\":\"walk\",\"session\":\"a\",\"x\":90,\"y\":30,\"z\":80}"),s,s);
            boolean ate = false;
            for (int i=0;i<3000 && pilot.active();i++) { pilot.tick(s,s); ate |= pilot.eating(); s.step(); }
            yes(ate && s.eaten.size()==1 && log.contains("Destination reached"),log+" "+s.eaten);
            same(90,s.feet()[0]);
            // With nothing to eat it just works on.
            s.bag.clear();
            s.hunger = 9;
            pilot.begin(Command.parse("{\"action\":\"walk\",\"session\":\"a\",\"x\":70,\"y\":30,\"z\":80}"),s,s);
            for (int i=0;i<3000 && pilot.active();i++) { pilot.tick(s,s); s.step(); }
            same(70,s.feet()[0]);
            yes(s.fine(),s.trouble());
        });
        all.put("plans a dish over several steps",() -> {
            Kitchen k = new Kitchen(Arrays.asList(
                    recipe("flour","h:flour:0",1,part("m:wheat:0")),
                    recipe("dough","h:dough:0",1,part("h:flour:0"),part("m:water:0"),part("h:bowl:0!")),
                    recipe("oven:toast","h:toast:0",1,part("h:dough:0")),
                    recipe("sandwich","h:sandwich:0",2,part("h:toast:0"),part("h:toast:0"),part("m:meat:32767","m:cheese:0"),part("h:knife:0!")),
                    recipe("loop","m:wheat:0",9,part("h:bale:0")),
                    recipe("bale","h:bale:0",1,part("m:wheat:0"))));
            Map<String,Integer> s = stock("m:wheat:0",5,"h:toast:0",1,"m:water:0",9,"h:bowl:0",1,"h:knife:0",1,"m:meat:3",1,"m:cheese:0",1);
            same("4: flourx3 doughx3 oven:toastx3 sandwichx2 {h:toast:0=1, m:cheese:0=1, m:meat:3=1, m:water:0=3, m:wheat:0=3} [h:bowl:0, h:knife:0]",plan(k.plan("h:sandwich:0",4,s)));
            yes(k.plan("h:sandwich:0",6,s)==null,"only two fillings");
            same(4,k.most("h:sandwich",8,s).portions);
            s.remove("h:knife:0");
            yes(k.plan("h:sandwich:0",2,s)==null,"no knife");
            same("[h:knife:0]",k.missing("h:sandwich",s));
            refused(() -> k.missing("h:cake:0",s),"No recipe");
            same("m:wheat:0",k.plan("h:flour:0",1,s).uses.keySet().iterator().next());
            yes(k.plan("m:wheat:0",10,stock())==null,"a circle ends");
        });
        all.put("the menu puts new dishes first",() -> {
            Kitchen k = new Kitchen(Arrays.asList(recipe("a","h:a:0",1,part("x:x:0")),recipe("b","h:b:0",1,part("x:x:0")),recipe("c","h:c:0",1,part("x:x:0")),
                    recipe("d","h:d:0",1,part("y:y:0")),recipe("e","harvestcraft:epicbaconItem:0",1,part("x:x:0"))));
            List<Meal.Food> dishes = Arrays.asList(food("h:a:0",9,9,2),food("h:b:0",5,5,0),food("h:c:0",7,7,0),food("h:d:0",20,20,0),food("harvestcraft:epicbaconItem:0",14,14,0));
            StringBuilder row = new StringBuilder();
            for (Kitchen.Plan p : k.menu(dishes,8,stock("x:x:0",3),9)) row.append(p.dish).append(' ').append(p.portions).append(", ");
            same("h:c:0 2, h:b:0 2, h:a:0 2, ",row);
        });
    }
}
