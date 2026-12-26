package dev.autoplayer.core;

/** What the walker has to know about the blocks. Coordinates are block coordinates. Only called on the game thread. */
public interface World {
    /** Sides in the order that ladders and walls use here. */
    int NORTH = 0, SOUTH = 1, WEST = 2, EAST = 3;
    int[] DX = {0,0,-1,1}, DZ = {-1,1,0,0};

    boolean loaded(int x,int y,int z);
    /** Something to bump into. */
    boolean solid(int x,int y,int z);
    /** Height of the collision box, 0 for none, .5 for a slab, 1 for a block, 1.5 for a fence. */
    double height(int x,int y,int z);
    boolean liquid(int x,int y,int z);
    boolean climbable(int x,int y,int z);
    /** Side of the block that a ladder hangs on, or -1. */
    int wall(int x,int y,int z);
    /** Hurts when touched. Lava is both liquid and a hazard. */
    boolean hazard(int x,int y,int z);
    /** May be dug away. Only natural ground, never a machine, a chest, bedrock or anything that somebody built. */
    boolean breakable(int x,int y,int z);
    /** Logs, leaves and other things that grow. */
    boolean plant(int x,int y,int z);
    /** Sand and gravel. */
    boolean falls(int x,int y,int z);
    /** Ticks to dig this with the best tool in the bag. */
    double effort(int x,int y,int z);
    /** Name with damage, such as minecraft:log:1. */
    String name(int x,int y,int z);
    boolean log(int x,int y,int z);
    boolean sapling(int x,int y,int z);
    /** Dirt or grass, where a tree can grow. */
    boolean soil(int x,int y,int z);
    /** Nothing above keeps out the light. */
    boolean sky(int x,int y,int z);
    /** Has a screen or content. Never a block to click on by accident. */
    boolean machine(int x,int y,int z);
    boolean grave(int x,int y,int z);
    /** 0 for no crop, 1 while it grows, 2 when it is ripe. */
    int crop(int x,int y,int z);
    /** 0 for no crop sticks, 1 for empty ones, 2 when something grows on them. */
    int sticks(int x,int y,int z);
    /** What to plant again after this crop was dug out, or null when a right click harvests it and leaves the plant. */
    String seed(int x,int y,int z);
    /** Number of layers, 256 in 1.7.10. */
    int layers();
    /** Finds blocks by name, in every kind of rock when it is an ore. Throws IllegalArgumentException for an unknown name. */
    Kind kind(String id);

    interface Kind {
        boolean at(int x,int y,int z);
        boolean ore();
    }
}
