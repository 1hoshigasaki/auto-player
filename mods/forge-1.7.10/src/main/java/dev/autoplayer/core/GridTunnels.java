package dev.autoplayer.core;

import java.util.Collection;
import java.util.HashSet;
import java.util.Set;

/** A P2P frequency is a time in milliseconds here, and only 16 bits in 1.20.1. The scripts get a short number for it. */
public final class GridTunnels {
    /** 1 to 65535, and 0 for a tunnel without a frequency. */
    public static int number(long frequency) {
        if (frequency==0) return 0;
        long mixed = frequency^frequency>>>16^frequency>>>32^frequency>>>48;
        return 1+(int) ((mixed&0xffff)%65535);
    }
    /** Which of the inputs has this number. Two with the same number are never guessed between. */
    public static int input(long[] inputs,int number) {
        int found = -1;
        for (int i=0;i<inputs.length;i++) if (number>0 && number(inputs[i])==number) {
            if (found>=0) throw new IllegalArgumentException("Two inputs share that number. Take one down and place it again");
            found = i;
        }
        return found;
    }
    /** The wished frequency, or the next one whose number nobody has. */
    public static long fresh(long wish,Collection<Long> taken) {
        Set<Integer> numbers = new HashSet<>();
        for (long f : taken) numbers.add(number(f));
        if (numbers.size()>=65535) throw new IllegalArgumentException("Too many tunnels");
        long f = Math.max(1,wish);
        while (numbers.contains(number(f))) f++;
        return f;
    }
}
