package dev.autoplayer.core;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;

/** All tests of the core, without JUnit. Exit code 1 when one fails. An argument runs only the tests with that text in the name. */
public final class Tests {
    interface Test { void run() throws Exception; }
    private static final Map<String,Test> ALL = new java.util.LinkedHashMap<>();
    static void yes(boolean ok,Object what) { if (!ok) throw new AssertionError(String.valueOf(what)); }
    static void same(Object want,Object got) { if (!String.valueOf(want).equals(String.valueOf(got))) throw new AssertionError("Expected "+want+" but got "+got); }
    static void refuses(String text) {
        try { Command.parse(text); } catch (IllegalArgumentException fine) { return; }
        throw new AssertionError("Accepted "+text);
    }

    // ---- Running a job in the simulated world
    static String run(Sim sim,Job job,int most) {
        for (int i=0;i<most;i++) {
            String done = job.tick();
            sim.step();
            if (done!=null) return done;
        }
        return "Test ran out of ticks at "+Arrays.toString(sim.feet());
    }
    static Go go(Sim sim,Goal goal,boolean dig,boolean place) { return new Go(sim,sim,goal,dig,place,6000,"test"); }
    static void reaches(Sim sim,int x,int y,int z,boolean dig,boolean place) {
        String said = run(sim,go(sim,Goal.block(x,y,z),dig,place),6000);
        yes(said.equals("Destination reached"),said+" at "+sim.x+"/"+sim.y+"/"+sim.z);
        same(Arrays.toString(new int[]{x,y,z}),Arrays.toString(sim.feet()));
        yes(sim.fine(),sim.trouble());
    }
    static List<Finder.Step> way(Sim sim,Goal goal,boolean dig,int blocks,Finder.State want) {
        int[] c = Go.cell(sim,sim);
        Finder finder = new Finder(sim,goal,new Finder.Options().dig(dig).place(blocks),c[0],c[1],c[2]);
        while (finder.work(5_000_000L)==Finder.State.WORKING);
        same(want,finder.state());
        return finder.path();
    }
    static boolean has(List<Finder.Step> way,Finder.Move move) { for (Finder.Step s : way) if (s.move==move) return true; return false; }

    // ---- HTTP
    static String[] call(int port,String head,String body) throws Exception {
        try (Socket s = new Socket("127.0.0.1",port)) {
            byte[] b = body==null ? new byte[0] : body.getBytes(StandardCharsets.UTF_8);
            s.getOutputStream().write((head+(body==null ? "" : "Content-Length: "+b.length+"\r\n")+"\r\n").getBytes(StandardCharsets.UTF_8));
            s.getOutputStream().write(b);
            s.setSoTimeout(5000);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            InputStream in = s.getInputStream();
            byte[] part = new byte[4096];
            for (int n;(n = in.read(part))>0;) out.write(part,0,n);
            String all = new String(out.toByteArray(),StandardCharsets.UTF_8);
            int cut = all.indexOf("\r\n\r\n");
            return new String[]{all.split(" ")[1],all.substring(0,cut),all.substring(cut+4)};
        }
    }
    static int port(BridgeServer b) { return Integer.parseInt(b.url().substring(b.url().lastIndexOf(':')+1)); }
    /** The same headers that urllib sends in client.py. */
    static String head(BridgeServer b,String what,String more) {
        return what+" HTTP/1.1\r\nAccept-Encoding: identity\r\nHost: 127.0.0.1:"+port(b)+"\r\nUser-Agent: Python-urllib/3.10\r\nConnection: close\r\n"+more;
    }
    static String[] state(BridgeServer b) throws Exception { return call(port(b),head(b,"GET /api/state",""),null); }
    static String token(BridgeServer b) throws Exception {
        for (String line : state(b)[1].split("\r\n")) if (line.startsWith("X-Auto-Player: ")) return line.substring(15);
        throw new AssertionError("No token");
    }
    static String[] post(BridgeServer b,String token,String body) throws Exception {
        return call(port(b),head(b,"POST /api/command","Content-Type: application/json\r\nX-Auto-Player: "+token+"\r\n"),body);
    }

    static final String WALK = "{\"action\":\"walk\",\"session\":\"abc\",\"x\":15,\"y\":64,\"z\":-5}", STOP = "{\"action\":\"stop\"}",
            MINE = "{\"action\":\"mine\",\"session\":\"abc\",\"block\":\"gregtech:gt.blockores:35\",\"count\":2}";

    static {
        ALL.put("json",() -> {
            Object v = Json.parse(" {\"a\" : [1, -2.5e3, true, null, \"x\\n\\u00e9\\\"\"], \"b\":{}} ");
            same("{\"a\":[1,-2.5e3,true,null,\"x\\u000aé\\\"\"],\"b\":{}}",Json.write(v));
            for (String bad : new String[]{"","{","[1,]","{\"a\":1,\"a\":2}","01","1 2","\"a","{'a':1}","nul","[1.]","\"\\x\""})
                try { Json.parse(bad); throw new AssertionError("Accepted "+bad); } catch (IllegalArgumentException fine) {}
            StringBuilder deep = new StringBuilder();
            for (int i=0;i<100;i++) deep.append('[');
            try { Json.parse(deep.toString()); throw new AssertionError(); } catch (IllegalArgumentException fine) {}
            same("[null,1.5]",Json.write(Arrays.asList(Double.NaN,1.5)));
        });
        ALL.put("commands",() -> {
            same("gregtech:gt.blockores:35",Command.parse(MINE).block);
            same(-5,Command.parse(WALK).z);
            for (String bad : new String[]{WALK.replace("64","1.5"),WALK.replace("15","\"15\""),WALK.replace("15","30000000"),MINE.replace("2}","0}"),
                    MINE.replace("2}","65}"),MINE.replace(":35",":32767"),MINE.replace("gregtech:","/give "),MINE.replace("mine","chat"),STOP.replace("}",",\"x\":0}"),
                    WALK.replace("walk","scout"),"null","[]","{}",WALK.replace("}",",\"side\":\"up\"}")}) refuses(bad);
            String side = WALK.replace("}",",\"side\":\"west\"}"), many = WALK.replace("}",",\"count\":16}");
            for (String op : new String[]{"inspect","connect","output_items","output_fluids","shutter","face","uncover"}) same("west",Command.parse(side.replace("walk",op)).side);
            refuses(side.replace("walk","inspect").replace("west","left"));
            for (String op : new String[]{"platform","gaps","circuit","grove","toggle"}) same(16,Command.parse(many.replace("walk",op)).count);
            same("up",Command.parse(many.replace("walk","gaps")).side);
            refuses(many.replace("walk","circuit").replace("16","25"));
            same(0,Command.parse(many.replace("walk","circuit").replace("16","0")).count);
            String cell = side.replace("}",",\"item\":\"IC2:itemFluidCell\"}");
            same(0,Command.parse(cell.replace("walk","fill")).count);
            same(1,Command.parse(cell.replace("walk","drain").replace("\"side\"","\"slot\":0,\"side\"")).count);
            String move = cell.replace("}",",\"count\":3}");
            for (String op : new String[]{"insert","extract","ae_request","ae_store","ae_take"}) same(3,Command.parse(move.replace("walk",op)).count);
            same(40,Command.parse("{\"action\":\"craft\",\"session\":\"a\",\"recipe\":\"craft:1f\",\"count\":40}").count);
            same(1,Command.parse("{\"action\":\"craft\",\"session\":\"a\",\"recipe\":\"craft:1f\"}").count);
            for (String op : new String[]{"survey","bucket","lava","gate","claim","loadout","prospect","yard"}) same(op,Command.parse("{\"action\":\""+op+"\",\"session\":\"a\"}").action);
            yes(!new Command("insert","a",0,0,0,"minecraft:coal:0",0,"up").sound(),"count 0");
            yes(!new Command("op","a",0,0,0,"",1,"up").sound(),"unknown action over the network");
            yes(new Command("fill","a",0,0,0,"minecraft:bucket",0,"up").sound(),"fill");
        });
        ALL.put("server",() -> {
            try (BridgeServer b = new BridgeServer(0)) {
                int port = port(b);
                b.publish(Collections.singletonMap("status","waiting"));
                same("{\"status\":\"waiting\"}",state(b)[2]);
                String token = token(b);
                same(403,call(port,head(b,"GET /api/state","Origin: https://example.org\r\n"),null)[0]);
                same(403,call(port,"GET /api/state HTTP/1.1\r\nHost: evil.example:"+port+"\r\n",null)[0]);
                same(404,call(port,head(b,"GET /etc/passwd",""),null)[0]);
                same(503,call(port,head(b,"GET /api/recipes",""),null)[0]);
                b.catalog = new byte[]{1,2,3};
                yes(call(port,head(b,"GET /api/recipes",""),null)[1].contains("Content-Encoding: gzip"),"gzip");
                same(403,post(b,"wrong",WALK)[0]);
                same(403,call(port,head(b,"POST /api/command","X-Auto-Player: "+token+"\r\nContent-Type: text/plain\r\n"),WALK)[0]);
                same(405,call(port,head(b,"PUT /api/command",""),WALK)[0]);
                char[] big = new char[16385];
                Arrays.fill(big,'a');
                same(413,post(b,token,new String(big))[0]);
                same(400,post(b,token,"{}")[0]);
                yes(b.poll()==null,"nothing queued");
                same(202,post(b,token,MINE)[0]);
                same(409,post(b,token,WALK)[0]);
                same(202,post(b,token,STOP)[0]);
                same(409,post(b,token,WALK)[0]);
                same("stop",b.poll().action);
                yes(b.poll()==null,"stop took the place");
                same(202,post(b,token,WALK)[0]);
                same(-5,b.poll().z);
                same(202,post(b,token,MINE)[0]);
                b.discard();
                yes(b.poll()==null,"discarded");
                try (Socket idle = new Socket("127.0.0.1",port); Socket mute = new Socket("127.0.0.1",port)) {  // Two callers that say nothing.
                    yes(idle.isConnected() && mute.isConnected(),"connected");
                    same(200,state(b)[0]);
                }
                same(202,post(b,token,WALK)[0]);
                Thread.sleep(2100);
                yes(b.poll()==null,"A command of two seconds ago is too old");
            }
        });
        ALL.put("walk flat, slab, steps and slants",() -> {
            Sim s = new Sim(10).stand(20,10,20);
            s.box(30,10,0,30,10,60,'#');
            s.box(31,10,0,33,11,60,'#');
            s.box(25,10,0,25,10,60,'s');
            List<Finder.Step> way = way(s,Goal.block(40,10,28),false,0,Finder.State.WHOLE);
            yes(has(way,Finder.Move.UP) && has(way,Finder.Move.FALL) && has(way,Finder.Move.DIAGONAL),way);
            reaches(s,40,10,28,false,false);
            same(0,s.dug+s.placed);
            yes(s.ticks<220,"Took "+s.ticks);
        });
        ALL.put("walls and fences are walked around, never dug",() -> {
            Sim s = new Sim(10).stand(20,10,20);
            s.box(25,10,10,25,13,30,'#');
            s.box(28,10,5,28,10,25,'f');
            reaches(s,32,10,20,false,false);
            same(0,s.dug+s.placed);
            s = new Sim(10).stand(20,10,20);
            s.box(15,10,15,25,12,25,'m');
            s.box(16,10,16,24,12,24,'.');
            way(s,Goal.block(40,10,20),true,64,Finder.State.WHOLE);  // Over the top on blocks, or under the wall.
            s.box(15,9,15,25,9,25,'m');
            s.box(15,13,15,25,13,25,'m');
            way(s,Goal.block(40,10,20),true,64,Finder.State.NOTHING);
            same(0,s.machines);
        });
        ALL.put("falls three at most",() -> {
            for (int deep=1;deep<=4;deep++) {
                Sim s = new Sim(20).stand(20,20,20);
                s.box(25,20-deep,0,159,19,159,'.');
                if (deep<4) reaches(s,30,20-deep,20,false,false);
                else way(s,Goal.block(30,16,20),false,0,Finder.State.NOTHING);
            }
            Sim s = new Sim(30).stand(20,30,20);  // Deep water catches a longer fall.
            s.box(25,10,0,159,29,159,'.');
            s.box(25,10,0,159,13,159,'w');
            String said = run(s,go(s,Goal.near(27,13,20,2),false,false),3000);
            same("Destination reached",said);
            yes(s.fine(),s.trouble());
        });
        ALL.put("leaps over a gap but not over lava",() -> {
            for (int dir=0;dir<4;dir++) {
                Sim s = new Sim(20).stand(80,20,80);
                int dx = World.DX[dir], dz = World.DZ[dir];
                for (int i=-80;i<80;i++) for (int y=17;y<20;y++) s.set(80+3*dx+(dx==0 ? i : 0),y,80+3*dz+(dz==0 ? i : 0),'.');
                reaches(s,80+6*dx,20,80+6*dz,false,false);
                Sim t = new Sim(20).stand(80,20,80);
                for (int i=-80;i<80;i++) for (int y=17;y<20;y++) t.set(80+3*dx+(dx==0 ? i : 0),y,80+3*dz+(dz==0 ? i : 0),y==17 ? 'l' : '.');
                way(t,Goal.block(80+6*dx,20,80+6*dz),false,0,Finder.State.NOTHING);
            }
        });
        ALL.put("ladders up, down and out at the side",() -> {
            for (int wall=0;wall<4;wall++) {
                Sim s = new Sim(30);
                int dx = World.DX[wall], dz = World.DZ[wall];
                for (int y=12;y<30;y++) s.rung(80,y,80,wall);
                // A room at the bottom, and a door halfway on the side across from the wall.
                s.box(78,12,78,82,14,82,'.');
                for (int y=12;y<15;y++) { s.rung(80,y,80,wall); s.set(80+dx,y,80+dz,'#'); }
                s.stand(80-3*dx,30,80-3*dz);
                int[] low = {80-2*dx,12,80-2*dz};
                reaches(s,low[0],low[1],low[2],false,false);
                reaches(s,80+3*dx,30,80+3*dz,false,false);
                for (int i=1;i<=3;i++) s.box(80-i*dx,20,80-i*dz,80-i*dx,21,80-i*dz,'.');
                reaches(s,80-3*dx,20,80-3*dz,false,false);
                same(0,s.dug+s.placed);
            }
        });
        ALL.put("swims across and up a bank",() -> {
            Sim s = new Sim(20).stand(20,20,20);
            s.box(25,14,0,45,19,159,'w');
            reaches(s,50,20,20,false,false);
            s.stand(35,14,20);
            reaches(s,50,20,24,false,false);
        });
        ALL.put("does not plan a dive longer than a breath",() -> {
            Sim s = new Sim(30).stand(20,30,20);
            s.box(25,10,15,25,29,25,'w');
            s.box(25,10,20,85,11,20,'w');   // A flooded tunnel of 60 blocks, then a room with air.
            s.box(85,10,18,90,14,22,'.');
            s.box(85,10,18,85,11,19,'#');
            way(s,Goal.block(88,10,20),false,0,Finder.State.NOTHING);
        });
        ALL.put("digs a way of two high and leaves the rest",() -> {
            Sim s = new Sim(40).stand(20,40,20);
            s.box(20,10,20,20,11,20,'.');
            s.stand(20,10,20);
            reaches(s,40,10,20,true,false);
            same(40,s.dug);  // 20 blocks, two high.
            s.stand(40,10,20);
            reaches(s,46,16,20,true,false);  // Stairs up.
            reaches(s,30,8,20,true,false);  // And down again.
        });
        ALL.put("bridges a canyon and climbs out of a pit",() -> {
            Sim s = new Sim(30).stand(20,30,20);
            s.box(25,5,0,32,29,159,'.');
            s.blocks = 20;
            reaches(s,40,30,20,false,true);
            yes(s.placed>=7 && s.placed<=8,"Placed "+s.placed);
            Sim t = new Sim(30).stand(20,30,20);
            t.box(20,24,20,21,29,21,'.');
            for (int a=19;a<=22;a++) for (int b=19;b<=22;b++) if (a<20 || a>21 || b<20 || b>21) t.box(a,24,b,a,29,b,'m');
            t.stand(20,24,20);
            t.blocks = 3;
            same(true,!run(t,go(t,Goal.block(30,30,20),false,true),3000).equals("Destination reached"));
            t.blocks = 10;
            t.stand(20,24,20);
            t.box(20,24,20,21,29,21,'.');
            reaches(t,30,30,20,false,true);
        });
        ALL.put("never opens water or lava, never digs up under gravel",() -> {
            for (char bad : new char[]{'w','l'}) {
                Sim s = new Sim(40);
                s.box(20,10,20,20,11,20,'.');
                s.box(28,8,14,32,14,26,bad);
                s.stand(20,10,20);
                reaches(s,40,10,20,true,true);
            }
            Sim s = new Sim(40);
            s.box(20,10,20,20,11,20,'.');
            s.box(26,12,10,30,25,30,'g');
            s.stand(20,10,20);
            reaches(s,40,10,20,true,false);
            s = new Sim(40);  // Two blocks of gravel are only more work.
            s.box(20,10,20,20,11,20,'.');
            s.box(24,12,0,24,13,159,'g');
            s.box(24,14,0,24,39,159,'m');
            s.box(24,1,0,24,9,159,'m');
            s.stand(20,10,20);
            reaches(s,30,10,20,true,false);
        });
        ALL.put("lava beside the way costs a detour",() -> {
            Sim s = new Sim(10).stand(20,10,20);
            s.box(24,9,20,36,9,20,'l');
            s.box(24,9,18,36,9,18,'l');
            List<Finder.Step> way = way(s,Goal.block(40,10,19),false,0,Finder.State.WHOLE);
            for (Finder.Step p : way) yes(p.x<24 || p.x>36 || p.z<17 || p.z>21,"Walks between the lava "+p);
            reaches(s,40,10,19,false,false);
        });
        ALL.put("goes on in parts when the ground is not loaded",() -> {
            Sim s = new Sim(10).stand(5,10,80);
            s.view = 40;
            s.box(60,10,20,60,14,140,'#');
            Go go = go(s,Goal.column(150,80),false,false);
            same("Destination reached",run(s,go,9000));
            same(150,s.feet()[0]);
            yes(s.fine(),s.trouble());
        });
        ALL.put("says so when there is no way, within limits",() -> {
            Sim s = new Sim(10).stand(80,10,80);
            s.box(100,10,0,100,14,159,'m');
            s.box(120,10,0,120,14,159,'m');
            String said = run(s,go(s,Goal.block(110,10,80),false,false),2000);
            yes(said.startsWith("No way found") || said.startsWith("Stuck"),said);
            Finder f = new Finder(s,Goal.block(110,10,80),new Finder.Options(),80,10,80);
            f.work(Long.MAX_VALUE/4);
            yes(f.expanded()<=40000,"nodes");
            Finder.Options few = new Finder.Options();
            few.nodes = 50;
            f = new Finder(s,Goal.block(110,10,80),few,80,10,80);
            f.work(Long.MAX_VALUE/4);
            same(50,f.expanded());
            Finder.Options brief = new Finder.Options().dig(true).place(64);
            brief.nanos = 20_000_000L;
            f = new Finder(s,Goal.block(80,2,140),brief,80,10,80);
            long begin = System.nanoTime();
            while (f.work(1_000_000L)==Finder.State.WORKING);
            yes(System.nanoTime()-begin<500_000_000L,"time limit");
        });
        ALL.put("the way is the cheapest one",() -> {
            // Against plain Dijkstra: a goal that promises nothing.
            Random dice = new Random(5);
            for (int round=0;round<12;round++) {
                Sim s = new Sim(10);
                for (int i=0;i<500;i++) s.box(20+dice.nextInt(30),10,20+dice.nextInt(30),20+dice.nextInt(30),10,20+dice.nextInt(30),'#');
                for (int i=0;i<200;i++) { int a = 20+dice.nextInt(30), b = 20+dice.nextInt(30); s.box(a,10,b,a,10+dice.nextInt(3),b,'#'); }
                s.box(20,10,20,20,14,20,'.');
                s.box(48,10,48,48,14,48,'.');
                s.stand(20,10,20);
                final Goal real = Goal.block(48,10,48);
                Goal blind = new Goal() {
                    public boolean reached(int x,int y,int z) { return real.reached(x,y,z); }
                    public double left(int x,int y,int z) { return 0; }
                };
                Finder a = new Finder(s,real,new Finder.Options().dig(true),20,10,20), b = new Finder(s,blind,new Finder.Options().dig(true),20,10,20);
                a.work(Long.MAX_VALUE/4);
                b.work(Long.MAX_VALUE/4);
                same(Finder.State.WHOLE,a.state());
                if (b.state()!=Finder.State.WHOLE) continue;  // It ran into the node limit.
                yes(Math.abs(a.cost()-b.cost())<.01,a.cost()+" against "+b.cost());
                yes(a.expanded()<b.expanded(),"The estimate saves work");
            }
        });
        ALL.put("random hills, caves, water and lava",() -> {
            int whole = 0, blocked = 0;
            for (int seed=0;seed<60;seed++) {
                Random dice = new Random(seed);
                Sim s = new Sim(12);
                for (int i=0;i<60;i++) {
                    int a = 40+dice.nextInt(60), b = 40+dice.nextInt(60), w = 1+dice.nextInt(6), h = 1+dice.nextInt(3);
                    char k = "####g.w.l".charAt(dice.nextInt(9));
                    if (k=='#' || k=='g') s.box(a,12,b,a+w,11+h,b+w,k);
                    else s.box(a,12-h,b,a+w,11,b+w,k);
                }
                s.box(39,10,39,41,11,41,'#');
                s.box(39,12,39,41,16,41,'.');
                s.box(104,10,104,108,11,108,'#');
                s.box(104,12,104,108,16,108,'.');
                s.stand(40,12,40);
                s.blocks = 40;
                boolean dig = seed%2==0;
                String said = run(s,go(s,Goal.block(106,12,106),dig,dig),6000);
                yes(s.fine(),"Seed "+seed+" "+s.trouble());
                if (said.equals("Destination reached")) whole++;
                else { yes(!dig,"Seed "+seed+" "+said); blocked++; }
            }
            yes(whole>=57,"Only "+whole+" of 60, blocked "+blocked);
        });
        ALL.put("tunnel of 3 by 3",() -> {
            for (int dir=0;dir<4;dir++) for (int hammer=0;hammer<2;hammer++) {
                Sim s = new Sim(40);
                s.box(79,10,79,81,12,81,'.');
                s.stand(80,10,80);
                s.hammer = hammer==1;
                Lane lane = new Lane(80,10,80,World.DX[dir],World.DZ[dir],15,0);
                Drive drive = new Drive(s,s,null,Collections.singletonList(lane),true);
                same("Tunnel finished",run(s,drive,6000));
                yes(s.fine(),s.trouble());
                for (int n=1;n<=15;n++) for (int side=-1;side<=1;side++) for (int up=0;up<3;up++) yes(!s.solid(lane.px(n,side),10+up,lane.pz(n,side)),"Left a block at "+n);
                same(14*9,s.dug);
                yes(s.ticks<(s.hammer ? 14*8+200 : 14*9*8+300),"Took "+s.ticks);
            }
        });
        ALL.put("tunnel stops before lava",() -> {
            Sim s = new Sim(40);
            s.box(79,10,79,81,12,81,'.');
            s.box(90,8,70,95,16,82,'l');
            s.stand(80,10,80);
            String said = run(s,new Drive(s,s,null,Collections.singletonList(new Lane(80,10,80,1,0,20,0)),true),6000);
            yes(said.startsWith("The next slice is not safe"),said);
            yes(s.fine(),s.trouble());
            yes(s.feet()[0]>=86,"Stopped early at "+s.feet()[0]);
        });
        ALL.put("ladder shaft down and back up",() -> {
            Sim s = new Sim(50).stand(80,50,80);
            s.ladders = 40;
            Shaft shaft = new Shaft(s,s,15);
            same("Shaft finished at 15",run(s,shaft,9000));
            yes(s.fine(),s.trouble());
            same(5,s.ladders);
            same(35,s.dug);
            same(15,s.feet()[1]);
            reaches(s,84,50,84,false,false);
            same(35,s.dug);
        });
        ALL.put("shaft refuses caves, fluids and too few ladders",() -> {
            for (char bad : new char[]{'.','w','l'}) {
                Sim s = new Sim(50).stand(80,50,80);
                s.ladders = 64;
                s.box(76,20,76,84,24,84,bad);
                try { new Shaft(s,s,10); throw new AssertionError("Dug into "+bad); } catch (IllegalArgumentException fine) {}
                Map<String,Object> found = Shaft.probe(s,80,10,80);
                same(50,((int[]) found.get("top"))[1]);
                int[] top = (int[]) found.get("top");
                int d = bad=='.' ? 0 : 1;
                yes(top[0]<76-d || top[0]>84+d || top[2]<76-d || top[2]>84+d,"Over the cave at "+Arrays.toString(top));
                same(10,((int[]) found.get("bottom"))[1]);
            }
            Sim s = new Sim(50).stand(80,50,80);
            s.ladders = 5;
            try { new Shaft(s,s,10); throw new AssertionError(); } catch (IllegalArgumentException fine) {}
        });
        ALL.put("snake rows walk no cell twice and leave little",() -> {
            Sim s = new Sim(60);
            Random dice = new Random(3);
            int all = 0;
            for (int x=70;x<92;x++) for (int z=72;z<88;z++) for (int y=20;y<23;y++) if (dice.nextInt(3)==0) { s.set(x,y,z,'o'); all++; }
            s.box(60,20,79,62,22,81,'.');
            s.stand(61,20,80);
            List<Lane> rows = Snake.plan(new Ground(s,true).ores(s.kind("a:ore")),61,20,80,32,12,10000,new HashSet<>());
            yes(rows.size()>=7,rows);
            Set<String> seen = new HashSet<>();
            int got = 0, long_ = 0;
            Lane before = null;
            for (Lane r : rows) {
                if (before!=null) same(before.px(before.length,0)+"/"+before.pz(before.length,0),r.x+"/"+r.z);
                for (int n=1;n<=r.length;n++) yes(seen.add(r.px(n,0)+"/"+r.pz(n,0)),"Twice in "+r+" of "+rows);
                got += r.ores;
                long_ += r.length;
                before = r;
            }
            yes(got>=all*.9,"Plans "+got+" of "+all);
            yes(long_<22*16/3*1.35,"Length "+long_);
        });
        ALL.put("mines a vein",() -> {
            for (int hammer=0;hammer<2;hammer++) {
                Sim s = new Sim(60);
                Random dice = new Random(8);
                int all = 0;
                for (int x=70;x<92;x++) for (int z=72;z<88;z++) for (int y=20;y<26;y++) if (dice.nextInt(3)==0) { s.set(x,y,z,'o'); all++; }
                s.box(85,20,80,89,25,84,'l');
                s.box(60,20,79,62,22,81,'.');
                s.stand(61,20,80);
                s.hammer = hammer==1;
                List<String> log = new ArrayList<>();
                Mine mine = new Mine(s,s,"a:ore",120,log::add);
                String said = run(s,mine,20000);
                yes(said.contains("× ore"),said+" "+log);
                yes(mine.broken()>=120,"Only "+mine.broken()+" "+log);
                yes(s.bag.get("ore")<=140,"Took "+s.bag.get("ore"));
                yes(s.fine(),s.trouble());
                yes(s.ticks<(s.hammer ? 2600 : 5200),"Took "+s.ticks+" "+log);
            }
        });
        ALL.put("mines scattered blocks and trees",() -> {
            Sim s = new Sim(20).stand(80,20,80);
            for (int i=0;i<4;i++) s.box(84+4*i,20,82,84+4*i,24,82,'t');
            Mine mine = new Mine(s,s,"minecraft:log",12,t -> {});
            yes(run(s,mine,9000).contains("× log"),"no logs");
            yes(mine.broken()>=12,"Only "+mine.broken());
            yes(s.fine(),s.trouble());
            s.rest = 1;
            mine = new Mine(s,s,"minecraft:log",12,t -> {});
            run(s,mine,900);
            same(0,mine.broken());
        });
        ALL.put("floor plan",() -> {
            Sim s = new Sim(20).stand(80,20,80);
            s.box(70,20,70,79,20,90,'#');
            int[] corner = (int[]) Terrain.plot(s,80,20,80,9).get("corner");
            boolean step = corner[0]<80 && corner[0]+9>70 && corner[2]<=90 && corner[2]+9>70;
            same(step ? 21 : 20,corner[1]);
            s.box(0,19,0,159,19,159,'m');
            s.box(70,20,70,79,20,90,'.');
            yes(Terrain.plot(s,80,20,80,9).isEmpty(),"Over a building");
        });
        ALL.put("the whole bridge over HTTP",() -> {
            final Sim s = new Sim(30).stand(80,30,80);
            final List<String> sent = new ArrayList<>();
            final Object[] place = {"world"}, answer = {null};
            final String[] hold = {""};
            Hub.Game game = new Hub.Game() {
                public Object place() { return place[0]; }
                public String hold() { return hold[0]; }
                public World world() { return s; }
                public Body body() { return s; }
                public void describe(Map<String,Object> state) { state.put("pos",s.feet()); state.put("mode","survival"); }
                public Map<String,Object> read(Command c) { return null; }
                public void submit(Command c) { sent.add(c.action); Map<String,Object> r = new HashMap<>(); r.put("action",c.action); r.put("ok",true); r.put("data",new HashMap<>()); answer[0] = r; }
                @SuppressWarnings("unchecked") public Map<String,Object> result() { Object r = answer[0]; answer[0] = null; return (Map<String,Object>) r; }
                public boolean busy() { return false; }
                public void cancel() {}
                public Set<String> workshop() { return Command.set("craft"); }
                public List<String> features() { return Collections.emptyList(); }
            };
            try (BridgeServer b = new BridgeServer(0)) {
                Hub hub = new Hub(b,game);
                hub.tick();
                String token = token(b), session = hub.session();
                yes(state(b)[2].contains("\"status\":\"ready\""),state(b)[2]);
                yes(state(b)[2].contains("\"baritone\":{\"active\":false,\"state\":\"Idle\""),"idle");
                same(202,post(b,token,WALK)[0]);
                hub.tick();
                yes(state(b)[2].contains("Rejected · stale session"),"stale");
                String walk = "{\"action\":\"walk\",\"session\":\""+session+"\",\"x\":90,\"y\":30,\"z\":85}";
                same(202,post(b,token,walk)[0]);
                hub.tick();
                yes(state(b)[2].contains("Walking to 90 / 30 / 85") && state(b)[2].contains("\"active\":true"),state(b)[2]);
                for (int i=0;i<200;i++) { s.step(); hub.tick(); }
                yes(state(b)[2].contains("Destination reached") && state(b)[2].contains("\"pos\":[90,30,85]"),state(b)[2]);
                same(202,post(b,token,"{\"action\":\"craft\",\"session\":\""+session+"\",\"recipe\":\"craft:1\"}")[0]);
                hub.tick(); hub.tick();
                same("[craft]",sent);
                yes(state(b)[2].contains("\"result\":{\"action\":\"craft\"") || state(b)[2].contains("craft completed"),"receipt");
                same(202,post(b,token,"{\"action\":\"probe\",\"session\":\""+session+"\",\"x\":90,\"y\":10,\"z\":85}")[0]);
                hub.tick();
                yes(state(b)[2].contains("\"top\":[90,30,85]"),state(b)[2]);
                same(202,post(b,token,"{\"action\":\"anchor\",\"session\":\""+session+"\",\"x\":90,\"z\":85}")[0]);
                hub.tick();
                yes(state(b)[2].contains("cannot do anchor yet"),"missing commands are refused aloud");
                post(b,token,walk.replace("90","60"));
                hub.tick();
                for (int i=0;i<20;i++) { s.step(); hub.tick(); }
                same(202,post(b,token,STOP)[0]);
                hub.tick();
                yes(!s.forward && !hub.session().equals(session),"Stop lets go of the keys and ends the session");
                session = hub.session();
                post(b,token,walk.replaceAll("session\":\"[^\"]*","session\":\""+session).replace("90","60"));
                hub.tick();
                hold[0] = "Low health";
                for (int i=0;i<6;i++) { s.step(); hub.tick(); }
                yes(!s.forward && state(b)[2].contains("\"status\":\"hold\""),"A hold stops the job");
                hold[0] = "";
                place[0] = null;
                hub.tick();
                yes(state(b)[2].contains("\"status\":\"waiting\""),"left");
            }
        });
        ALL.put("a bot that cannot die logs its deaths",() -> {
            Mortal m = new Mortal();
            Map<String,Object> facts = new HashMap<>();
            facts.put("by","Zombie");
            m.calm(200,true,0,1,64,1);
            Mortal.Fate one = m.dies(1000,"mob",0,5,60,5,facts);
            same("Zombie",one.line.get("by"));
            yes(one.move==null && m.total()==1,"stands up where it fell");
            yes(m.dies(1050,"mob",0,5,60,5,facts).line==null && m.total()==1,"a rest after each death");
            m.calm(1060,true,0,5,60,5);
            same(2,m.dies(1200,"mob",0,5,60,5,facts).line.get("row"));
            Mortal.Fate third = m.dies(1400,"lava",0,5,60,5,facts);
            same("[0, 1, 64, 1]",Arrays.toString(third.move));  // Not the place among the zombies.
            same(1,m.dies(9000,"fall",0,5,60,5,facts).line.get("row"));
            yes(m.dies(20000,"outOfWorld",1,5,-60,5,facts).move!=null,"out of the void at once");
            yes(new Mortal().dies(0,"outOfWorld",1,5,-60,5,facts).move.length==0,"the spawn when no safe place is known");
        });
        ALL.put("comes up for air",() -> {
            Sim s = new Sim(30).stand(80,30,80);
            s.box(78,20,78,82,25,82,'w');
            s.box(78,26,78,82,26,82,'m');
            s.box(78,26,78,78,26,82,'.');  // A roof with one row open.
            s.stand(81,20,81);
            s.air = 119;
            List<String> log = new ArrayList<>();
            Pilot pilot = new Pilot(log::add);
            for (int i=0;i<400 && !log.contains("Breathing again");i++) { pilot.tick(s,s); s.step(); }
            yes(log.contains("Breathing again"),log+" at "+Arrays.toString(s.feet()));
            yes(s.fine(),s.trouble());
        });
    }

    public static void main(String[] args) {
        BuildTests.add(ALL);
        HomeTests.add(ALL);
        TravelTests.add(ALL);
        CensusTests.add(ALL);
        int failed = 0, ran = 0;
        for (Map.Entry<String,Test> t : ALL.entrySet()) {
            if (args.length>0 && !t.getKey().contains(args[0])) continue;
            long begin = System.nanoTime();
            ran++;
            try {
                t.getValue().run();
                System.out.printf("ok    %5d ms  %s%n",(System.nanoTime()-begin)/1_000_000,t.getKey());
            } catch (Throwable e) {
                failed++;
                System.out.printf("FAIL  %5d ms  %s: %s%n",(System.nanoTime()-begin)/1_000_000,t.getKey(),e);
                for (StackTraceElement at : e.getStackTrace()) if (at.getClassName().contains("Tests") && !at.getMethodName().matches("yes|same")) { System.out.println("        "+at); break; }
            }
        }
        System.out.println(ran-failed+" of "+ran+" passed");
        System.exit(failed>0 || ran==0 ? 1 : 0);
    }
}
