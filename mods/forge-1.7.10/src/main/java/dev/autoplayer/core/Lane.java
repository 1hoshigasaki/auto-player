package dev.autoplayer.core;

/** One straight tunnel, 3 wide and 3 high. The player stands on the start cell and digs in one direction. Same rules as Lane for 1.20.1. */
public final class Lane {
    public interface Rock {
        boolean ore(int x,int y,int z);
        /** Fluid, machine, ladder, bedrock or not loaded. */
        boolean bad(int x,int y,int z);
        boolean floor(int x,int y,int z);
    }
    public final int x, y, z, dx, dz, length, ores;

    public Lane(int x,int y,int z,int dx,int dz,int length,int ores) {
        this.x = x;
        this.y = y;
        this.z = z;
        this.dx = dx;
        this.dz = dz;
        this.length = length;
        this.ores = ores;
    }
    /** Slices count from 1. Slice 0 is where the player starts. */
    int px(int slice,int side) { return x+dx*slice+dz*side; }
    int pz(int slice,int side) { return z+dz*slice+dx*side; }
    int along(int px,int pz) { return (px-x)*dx+(pz-z)*dz; }
    int aside(int px,int pz) { return (px-x)*dz+(pz-z)*dx; }

    /** A slice keeps one block of distance to anything that must not be opened or broken. */
    static boolean safe(Rock rock,int x,int y,int z,int dx,int dz) {
        if (!rock.floor(x,y-1,z)) return false;
        for (int ahead=-1;ahead<=1;ahead++) for (int side=-2;side<=2;side++) for (int up=-1;up<=3;up++)
            if (rock.bad(x+dx*ahead+dz*side,y+up,z+dz*ahead+dx*side)) return false;
        return true;
    }
    @Override public String toString() { return x+"/"+y+"/"+z+" "+(dx!=0 ? dx>0 ? "east" : "west" : dz>0 ? "south" : "north")+" "+length; }
}
