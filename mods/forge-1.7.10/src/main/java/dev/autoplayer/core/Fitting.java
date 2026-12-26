package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Puts parts into a piece of Mechanical Armor on the Modification Table, or takes them out, by clicks in its screen.
 * The screen itself says what fits where: a frame first, then a core, then augments. Closing it gives the armor back.
 */
public final class Fitting implements Errand {
    /** Places of the screen: 0 armor, 1 frame, 2 core, then the augments row by row. */
    public interface Table {
        void open();
        boolean ready();
        void shut();
        int places();
        /** What lies there, or null. */
        String at(int place);
        /** The slot of the bag with this item, or -1. */
        int find(String item);
        /** An empty slot of the bag, or -1. */
        int free();
        /** This item of the bag may go to this empty place now. */
        boolean fits(int place,int slot);
        boolean takes(int place);
        void clickPlace(int place);
        void clickBag(int slot);
        /** Something hangs on the mouse. */
        boolean carries();
    }
    static final int PAUSE = 4, OPEN = 60;
    private final Table table;
    private final String armor;
    private final boolean off;
    private final List<String> left, done = new ArrayList<>();
    private final List<String> refused = new ArrayList<>();
    private int wait, waited, step, slot = -1, place = -1;
    private boolean opened, dressed;

    public Fitting(Table table,Command c) {
        this.table = table;
        off = c.action.equals("strip");
        left = GridWords.split(c.block);
        armor = left.remove(0);
        Go.check(table.find(armor)>=0,"Put "+armor+" into the bag first");
        for (String part : left) Go.check(off || table.find(part)>=0,"Missing "+part);
    }
    @Override public boolean tough() { return opened; }
    @Override public void end() { if (opened) table.shut(); }
    @Override public Map<String,Object> tick() {
        if (!opened) { table.open(); opened = true; return null; }
        if (!dressed && !table.ready()) { Go.check(++waited<OPEN,"The table does not open. It must be visible and within reach"); return null; }
        Go.check(table.ready(),"The table was closed");
        if (++wait<PAUSE) return null;
        wait = 0;
        if (step>0) return move();
        if (!dressed) {
            if (table.at(0)!=null) { dressed = true; return null; }
            Go.check(++waited<OPEN,"The table does not take "+armor);
            begin(table.find(armor),0);
            return null;
        }
        // Whatever fits now. A core only fits after its frame, so the order comes by itself.
        for (int i=0;i<left.size();i++) {
            if (off) {
                for (int p=table.places()-1;p>0;p--) if (same(table.at(p),left.get(i)) && table.takes(p)) {
                    Go.check(table.free()>=0,"Need inventory space");
                    done.add(left.remove(i));
                    begin(table.free(),p);
                    return null;
                }
                continue;
            }
            int from = table.find(left.get(i));
            for (int p=1;p<table.places() && from>=0;p++) if (table.at(p)==null && table.fits(p,from)) {
                done.add(left.remove(i));
                begin(from,p);
                return null;
            }
        }
        refused.addAll(left);
        List<String> has = new ArrayList<>();
        for (int p=1;p<table.places();p++) if (table.at(p)!=null) has.add(table.at(p));
        return Flight.row("armor",armor,off ? "removed" : "added",done,"refused",refused,"parts",has);
    }
    private static boolean same(String a,String b) { return a!=null && (a.equals(b) || a.equals(b+":0")); }
    private void begin(int slot,int place) { this.slot = slot; this.place = place; step = 1; if (off && place>0) table.clickPlace(place); else table.clickBag(slot); }
    /** Second click to put it down, and a third when the rest of a stack is still on the mouse. */
    private Map<String,Object> move() {
        if (step==1) { if (off && place>0) table.clickBag(slot); else table.clickPlace(place); step = 2; return null; }
        if (table.carries()) {
            Go.check(++step<5,"The screen keeps hold of an item");
            table.clickBag(slot);
            return null;
        }
        step = 0;
        if (!off && place>0) Go.check(table.at(place)!=null,"The table did not take "+done.get(done.size()-1));
        return null;
    }
}
