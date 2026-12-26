package dev.autoplayer.core;

import java.util.List;
import java.util.Map;

/** The player, as far as the walker needs it. Everything goes through normal keys, looks and clicks. Called once a tick. */
public interface Body {
    double x();
    /** Height of the feet. In 1.7.10 posY of the own player is the height of the eyes, so take the box. */
    double y();
    double z();
    boolean ground();
    boolean wet();
    boolean climbing();
    /** Ticks of breath left, 300 when full. */
    int air();
    void look(double x,double y,double z);
    /** Holds these keys until the next call. */
    void keys(boolean forward,boolean jump,boolean sneak);
    /** Looks at a block and holds the attack button for this tick, with a fitting tool. False when it cannot be reached or seen. */
    boolean dig(int x,int y,int z,boolean wide);
    /** Lets go of the attack and the use button. */
    void rest();
    /** Puts a building block into this cell against its neighbour on that side. Side 4 is below. False when refused. */
    boolean place(int x,int y,int z,int side);
    /** The same with this item, which may also be a sapling or a seed. An empty name means any building block. */
    boolean lay(int x,int y,int z,int side,String item);
    /** How many of this the bag holds. An empty name counts all building blocks. */
    int held(String item);
    /** A right click on this block with an empty hand. False when it cannot be reached or seen, or when no hand is free. */
    boolean use(int x,int y,int z);
    /** The same with this item in the hand. */
    boolean apply(int x,int y,int z,String item);
    /** The first sapling in the bag, or null. */
    String sapling();
    boolean ladder(int x,int y,int z,int wall);
    int blocks();
    int ladders();
    /** The tool in use takes 3 by 3 blocks. */
    boolean wide();
    /** Whether the bag has a tool that gets a drop from this block. */
    boolean harvests(int x,int y,int z);
    int free();
    Map<String,Integer> bag();
    /** 20 when full. */
    int hunger();
    /** Everything in the bag that can be eaten. */
    List<Meal.Food> foods();
    /** Takes this into the hand. */
    boolean hold(String item);
    /** Starts to eat this, or goes on with it. False when that did not work in this tick. */
    boolean eat(String item);
    /** Cell of the nearest dropped item worth fetching, or null. */
    int[] drop();
}
