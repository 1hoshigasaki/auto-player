package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;

/** Runs one job at a time that moves the player. */
public final class Pilot {
    static final Set<String> ACTIONS = Command.set("walk","scout","return","trek","tunnel","dig","shaft","climb","mine","drift","platform","harvest","dive","scoop","seal","bonsai","eat","pattern");
    private static final int NEAR = 3, FAR = 256;
    private final Consumer<String> log;
    private World world;
    private Body body;
    private Job job;
    private Go air;
    /** A break to eat. The job goes on afterwards. */
    private Eat meal;
    private int ticks, blind, sated;

    Pilot(Consumer<String> log) { this.log = log; }
    boolean active() { return job!=null; }
    /** Looking for air comes before everything else. */
    boolean saving() { return air!=null; }

    void begin(Command c,World world,Body body) {
        Go.check(job==null,"Stop the current task first");
        this.world = world;
        this.body = body;
        int[] at = Go.cell(world,body);
        ticks = blind = sated = 0;
        boolean flat = c.action.equals("scout") || c.action.equals("trek"), goes = flat || Command.set("walk","return","tunnel").contains(c.action);
        if (goes) {
            Go.check(Math.hypot(c.x-at[0],c.z-at[2])<=FAR && (flat || c.y>=0 && c.y<world.layers()),"Choose a destination within 256 blocks and world bounds");
            if (at[0]==c.x && at[2]==c.z && (flat || at[1]==c.y)) { log.accept("Already at the destination"); return; }
        }
        String to = c.x+" / "+(flat ? "surface" : String.valueOf(c.y))+" / "+c.z;
        switch (c.action) {
            case "walk": case "scout":
                job = new Go(world,body,flat ? Goal.column(c.x,c.z) : Goal.block(c.x,c.y,c.z),false,false,2400,"Walk to "+to);
                log.accept("Walking to "+to);
                break;
            case "return": case "trek": case "tunnel": {
                boolean near = c.action.equals("tunnel");
                int limit = Math.min(12000,2400+30*(Math.abs(c.x-at[0])+Math.abs(c.z-at[2]))+(flat ? 0 : 60*Math.abs(c.y-at[1])));
                job = new Go(world,body,flat ? Goal.column(c.x,c.z) : near ? Goal.near(c.x,c.y,c.z,NEAR) : Goal.block(c.x,c.y,c.z),true,!near,limit,(near ? "Tunnel to " : "Return to ")+to);
                log.accept((near ? "Digging to " : "Returning to ")+to);
                break;
            }
            case "dig":
                job = new One(c.x,c.y,c.z);
                log.accept("Digging out "+to);
                break;
            case "shaft":
                Go.check(at[0]==c.x && at[2]==c.z,"Stand on the column first");
                job = new Shaft(world,body,c.y);
                log.accept("Digging a shaft from "+at[1]+" to "+c.y);
                break;
            case "climb":
                job = new Tower(at,c.y);
                log.accept("Climbing from "+at[1]+" to "+c.y);
                break;
            case "drift": {
                int side = java.util.Arrays.asList("north","south","west","east").indexOf(c.side);
                Go.check(side>=0,"A tunnel goes north, south, west or east");
                Go.check(at[0]==c.x && at[1]==c.y && at[2]==c.z,"Stand at the start of the tunnel first");
                job = new Drive(world,body,null,Collections.singletonList(new Lane(c.x,c.y,c.z,World.DX[side],World.DZ[side],c.count,0)),true);
                log.accept("Digging a tunnel of "+c.count+" to the "+c.side);
                break;
            }
            case "mine":
                job = new Mine(world,body,c.block,c.count,log);
                log.accept("Mining "+c.count+" × "+c.block);
                break;
            case "platform": {
                Floor floor = Floor.of(world,c);
                job = new Lay(world,body,floor);
                log.accept("Laying a "+(floor.roof ? "roof" : "platform")+" of "+floor.width+" by "+floor.depth+" at "+floor.x+" / "+floor.y+" / "+floor.z);
                break;
            }
            case "harvest":
                job = new Harvest(world,body,c.x,c.y,c.z,c.count,c.block);
                log.accept("Harvesting within "+c.count+" blocks of "+to);
                break;
            case "dive":
                job = new Dive(world,body,at,c.x,c.y,c.z);
                log.accept("Diving to the grave at "+to);
                break;
            case "scoop":
                job = new Scoop(world,body,c.block,c.count);
                log.accept("Scooping "+c.count+" × "+c.block);
                break;
            case "bonsai":
                job = new Bonsai(world,body,c.x,c.y,c.z,c.count,c.side,c.block);
                log.accept("Planting bonsais within "+c.count+" blocks of "+to);
                break;
            case "pattern":
                job = new Blueprint(world,body,c);
                log.accept("Building a pattern of "+c.cells.size()+" blocks at "+to);
                break;
            case "eat":
                job = new Eat(body,c.block);
                log.accept("Eating");
                break;
            case "seal":
                job = new Seal(world,body);
                log.accept("Closing off the lava");
                break;
            default: throw new IllegalArgumentException("This bridge cannot do "+c.action+" yet");
        }
    }

    void tick(World world,Body body) {
        if (breathes(world,body) || job==null || eats(body)) return;
        ticks++;
        String done = job.tick();
        if (done!=null) stop(done,false);
    }
    boolean eating() { return meal!=null || job instanceof Eat; }
    /** Hunger comes slowly, so it can wait until the bot stands on something. */
    private boolean eats(Body body) {
        if (meal==null) {
            if (sated-->0 || job instanceof Eat || job instanceof Diver || body.hunger()>Meal.FROM || !body.ground() || body.wet() || body.climbing()) return false;
            sated = 0;
            if (!Eat.able(body,"")) { sated = 1200; return false; }
            body.rest();
            meal = new Eat(body,"");
        }
        String said = meal.tick();
        if (said==null) return true;
        meal = null;
        // Nothing helped. Do not stop for it again every tick.
        sated = body.hunger()<=Meal.FROM ? 1200 : 0;
        log.accept(said);
        return true;
    }
    /** Swims to the nearest air when the breath runs low. Goes back to nothing, because the way it had led under water. */
    private boolean breathes(World world,Body body) {
        if (air==null) {
            // A diver looks after the air itself, and only the last of it is taken out of its hands.
            if (body.air()>=(job instanceof Diver ? 25 : 120)) return false;
            this.world = world;
            this.body = body;
            stop("Low air",false);
            air = new Go(world,body,Goal.air(world),true,false,600,"Looking for air");
            log.accept("Swimming to the next air");
        }
        String done = body.air()>=290 ? "Breathing again" : air.tick();
        // On top of the water. Keep the head out until the lungs are full.
        if (done!=null && body.air()<290 && !body.ground()) { body.rest(); body.keys(false,true,false); return true; }
        if (done==null) return true;
        air = null;
        body.rest();
        body.keys(false,false,false);
        log.accept(done);
        return false;
    }

    void stop(String reason,boolean manual) {
        if (job==null && !manual) return;
        job = null;
        air = null;
        meal = null;
        if (body!=null) { body.rest(); body.keys(false,false,false); }
        log.accept(reason);
    }
    /** The field is still called baritone in the state, because the Python side reads it by that name. */
    Map<String,Object> status() {
        Map<String,Object> s = new LinkedHashMap<>();
        s.put("active",job!=null || air!=null);
        s.put("state",air!=null ? "Moving" : job==null ? "Idle" : job instanceof Go && ((Go) job).planning() ? "Calculating" : "Moving");
        s.put("task",air!=null ? air.name() : meal!=null ? meal.name() : job==null ? "" : job.name());
        s.put("ticks",job==null ? 0 : ticks);
        return s;
    }

    /** One block at a place the player can reach. */
    private final class One implements Job {
        final int x, y, z;
        int waited;
        One(int x,int y,int z) {
            this.x = x;
            this.y = y;
            this.z = z;
            Ground ground = new Ground(world,false);
            Go.check(world.loaded(x,y,z) && world.solid(x,y,z),"Nothing to dig here");
            Go.check(world.breakable(x,y,z),"This block has to stay");
            Go.check(!ground.floods(x,y,z),"Water or lava would come in");
        }
        public String name() { return "Dig out a block"; }
        public String tick() {
            if (!world.solid(x,y,z)) return "Dug it out";
            body.keys(false,false,body.climbing());
            if (!body.dig(x,y,z,false) && ++blind>20) return "Block must be visible and within reach";
            return ++waited>200+3*world.effort(x,y,z) ? "The block does not break" : null;
        }
    }
    /** Straight up on blocks from the bag. */
    private final class Tower implements Job {
        final int y;
        final Walker walker;
        Tower(int[] at,int y) {
            this.y = y;
            Go.check(y>at[1] && y<=at[1]+64 && y<world.layers()-2,"Climb between 1 and 64 blocks");
            Go.check(body.blocks()>=y-at[1],"Need "+(y-at[1])+" blocks of dirt or cobblestone");
            List<Finder.Step> way = new ArrayList<>();
            for (int up=at[1]+1;up<=y;up++) way.add(new Finder.Step(at[0],up,at[2],Finder.Move.PILLAR));
            walker = new Walker(world,body,way,at[0],at[1],at[2],true,null,null);
        }
        public String name() { return "Climb to "+y; }
        public String tick() {
            Walker.Now now = walker.tick();
            return now==Walker.Now.GOING ? null : now==Walker.Now.THERE ? "Climbed to "+y : "Climb ended at "+(int) Math.floor(body.y())+". "+walker.trouble;
        }
    }
}
