package dev.autoplayer.core;

import java.util.List;
import java.util.Set;

/** Follows a way step by step with keys and clicks. Looks at the live world again before every step. */
final class Walker {
    enum Now { GOING, THERE, LOST }
    private final World world;
    private final Body body;
    private final Ground ground;
    private final List<Finder.Step> way;
    private final boolean dig;
    private int at, age, digs, blind;
    private Finder.Step last;
    /** Wanted blocks that were in the way. */
    private final World.Kind watch;
    private final Set<String> taken;
    String trouble = "";

    Walker(World world,Body body,List<Finder.Step> way,int x,int y,int z,boolean dig,World.Kind watch,Set<String> taken) {
        this.watch = watch;
        this.taken = taken;
        this.world = world;
        this.body = body;
        this.way = way;
        this.dig = dig;
        ground = new Ground(world,false);
        last = new Finder.Step(x,y,z,Finder.Move.START);
    }
    private Now lost(String why) {
        trouble = why;
        halt();
        return Now.LOST;
    }
    private void halt() {
        body.rest();
        body.keys(false,false,false);
    }
    private double away(int x,int z) { return Math.hypot(x+.5-body.x(),z+.5-body.z()); }
    private void toward(int x,int y,int z) { body.look(x+.5,y+1.62,z+.5); }

    private boolean arrived(Finder.Step to,boolean end) {
        double feet = body.y()-to.y;
        if (away(to.x,to.z)>(end ? .25 : .35) || feet<-.2 || feet>.9) return false;
        if (to.move==Finder.Move.CLIMB) return feet>=0;
        if (to.move==Finder.Move.SINK) return feet<.6;
        if (to.move==Finder.Move.PILLAR) return body.ground();
        if (to.move==Finder.Move.BRIDGE && !ground.floor(to.x,to.y-1,to.z)) return false;
        return body.ground() || body.wet() || body.climbing();
    }

    Now tick() {
        while (at<way.size() && arrived(way.get(at),at==way.size()-1)) {
            last = way.get(at++);
            age = digs = blind = 0;
        }
        if (at==way.size()) {
            halt();
            return Now.THERE;
        }
        Finder.Step to = way.get(at);
        boolean steady = body.ground() || body.wet() || body.climbing();
        if (away(to.x,to.z)>3 || body.y()<Math.min(last.y,to.y)-1.6 || body.y()>Math.max(last.y,to.y)+2.2) return lost("Left the way");
        if (++age>160) return lost("No progress");
        if (steady) for (int[] c : Finder.room(ground,last.x,last.y,last.z,to)) {
            if (ground.fits(c[0],c[1],c[2])) continue;
            if (!dig || ground.clear(c[0],c[1],c[2],true)>=Ground.NEVER) return lost("The way is blocked");
            age--;
            if (++digs>200+4*world.effort(c[0],c[1],c[2])) return lost("A block does not break");
            // Stand still at the last spot, otherwise the block may be out of reach or behind a corner.
            if (away(last.x,last.z)>.6 && !body.climbing()) {
                body.rest();
                toward(last.x,last.y,last.z);
                body.keys(true,body.wet(),false);
                return Now.GOING;
            }
            body.keys(false,body.wet() && body.y()<last.y+.2,body.climbing());
            if (watch!=null && watch.at(c[0],c[1],c[2])) taken.add(Snake.key(c[0],c[1],c[2]));
            if (!body.dig(c[0],c[1],c[2],false) && ++blind>40) return lost("Cannot reach a block");
            return Now.GOING;
        }
        body.rest();
        if (ground.hurts(to.x,to.y,to.z) || ground.hurts(to.x,to.y+1,to.z) || ground.hurts(to.x,to.y-1,to.z)) return lost("Danger ahead");
        return step(to);
    }

    private Now step(Finder.Step to) {
        double feet = body.y(), gone = (body.x()-last.x-.5)*Integer.signum(to.x-last.x)+(body.z()-last.z-.5)*Integer.signum(to.z-last.z);
        toward(to.x,to.y,to.z);
        switch (to.move) {
            case BRIDGE:
                if (ground.floor(to.x,to.y-1,to.z)) { body.keys(true,false,false); break; }
                // Sneak over the edge until the side of the block below can be seen, like a player does.
                if (gone<.62) { body.keys(true,false,true); break; }
                body.keys(false,false,true);
                if (body.blocks()<1) return lost("Out of blocks");
                if (age%4==0) body.place(to.x,to.y-1,to.z,side(to.x,to.z,last.x,last.z));
                break;
            case PILLAR:
                if (away(to.x,to.z)>.25) { body.keys(true,false,true); break; }
                if (ground.floor(last.x,last.y,last.z)) { body.keys(false,false,false); break; }
                body.keys(false,body.ground(),false);
                if (body.blocks()<1) return lost("Out of blocks");
                if (feet>last.y+1.02) body.place(last.x,last.y,last.z,4);
                break;
            case CLIMB: {
                int wall = world.wall(last.x,Math.max(last.y,(int) Math.floor(feet)),last.z);
                if (wall<0) wall = world.wall(last.x,last.y,last.z);
                if (wall<0) return lost("The ladder is gone");
                body.look(last.x+.5+2*World.DX[wall],feet+1.62,last.z+.5+2*World.DZ[wall]);
                body.keys(true,false,false);
                break;
            }
            case SINK:
                body.keys(away(to.x,to.z)>.25,false,false);
                break;
            case UP:
                // On a ladder the wall lifts the player. On the ground it takes a jump.
                body.keys(true,!body.climbing() && feet<to.y-.05 && (body.ground() || body.wet()),false);
                break;
            case LEAP:
                // Off early and slow down in the air, so it does not run past the landing.
                body.keys(gone<1.55 || body.ground() && gone<2,body.ground() && gone>.25 && gone<1,false);
                break;
            case FALL:
                body.keys(away(to.x,to.z)>.2,false,false);
                break;
            case SWIM:
                // An opening under water with a ceiling. Pushing against its edge from above lifts the player out again, so sink first.
                if (to.y<=last.y && !ground.fits(to.x,to.y+2,to.z)) body.keys(feet<to.y+.2 && away(to.x,to.z)>.2,feet<to.y,false);
                else body.keys(away(to.x,to.z)>.2,feet<to.y+.1,false);
                break;
            default:
                if (body.climbing() && !body.ground()) {
                    int wall = world.wall(last.x,(int) Math.floor(feet),last.z);
                    // Slid below the opening. Up again first, then hold on while stepping out.
                    if (feet<to.y && wall>=0) {
                        body.look(last.x+.5+2*World.DX[wall],feet+1.62,last.z+.5+2*World.DZ[wall]);
                        body.keys(true,false,false);
                    } else body.keys(feet<to.y+.18,false,feet<to.y+.18);  // Any higher and the head hits the lintel.
                } else body.keys(true,body.wet(),false);
        }
        return Now.GOING;
    }
    /** Side on which the neighbour lies. */
    static int side(int x,int z,int nx,int nz) { return nz<z ? World.NORTH : nz>z ? World.SOUTH : nx<x ? World.WEST : World.EAST; }
}
