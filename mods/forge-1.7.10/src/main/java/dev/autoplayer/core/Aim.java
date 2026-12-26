package dev.autoplayer.core;

/** Which neighbour a new block can be put against, by the rules for a player: a face in reach that looks at the eye, with nothing in between. */
final class Aim {
    static final double REACH = 4.3, EYE = 1.62;
    interface Holds { boolean at(int x,int y,int z); }

    /** Side as in Body.place, or -1. The player stands at px, feet, pz. */
    static int side(World world,Holds holds,double px,double feet,double pz,int x,int y,int z) {
        if (world.solid(x,y,z) || px+.31>x && px-.31<x+1 && pz+.31>z && pz-.31<z+1 && feet+1.8>y && feet<y+1) return -1;
        for (int side : new int[]{4,0,1,2,3}) {
            int dx = side<4 ? World.DX[side] : 0, dy = side<4 ? 0 : -1, dz = side<4 ? World.DZ[side] : 0;
            if (shows(world,px,feet,pz,x,y,z,side) && holds.at(x+dx,y+dy,z+dz)) return side;
        }
        return -1;
    }
    /** The neighbour on this side turns its face to the eye, in reach and with nothing in between. */
    static boolean shows(World world,double px,double feet,double pz,int x,int y,int z,int side) {
        int dx = side<4 ? World.DX[side] : 0, dy = side<4 ? 0 : -1, dz = side<4 ? World.DZ[side] : 0;
        double ey = feet+EYE, fx = x+.5+dx*.5, fy = y+.5+dy*.5, fz = z+.5+dz*.5;
        return (fx-px)*dx+(fy-ey)*dy+(fz-pz)*dz>=.06 && Math.sqrt((fx-px)*(fx-px)+(fy-ey)*(fy-ey)+(fz-pz)*(fz-pz))<=REACH && open(world,px,ey,pz,fx,fy,fz);
    }
    private static boolean open(World world,double x,double y,double z,double a,double b,double c) {
        int n = (int) (Math.sqrt((a-x)*(a-x)+(b-y)*(b-y)+(c-z)*(c-z))*16)+1;
        for (int i=0;i<n;i++) {
            double t = .985*i/n;
            if (world.solid((int) Math.floor(x+(a-x)*t),(int) Math.floor(y+(b-y)*t),(int) Math.floor(z+(c-z)*t))) return false;
        }
        return true;
    }
}
