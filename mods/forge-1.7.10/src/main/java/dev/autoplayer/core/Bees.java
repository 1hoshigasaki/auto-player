package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** What the bee commands decide, without any game class. Which pair breeds next is chosen in packs/gtnh/bees.py. */
public final class Bees {
    /** The numbers Forestry gives the chromosomes. Number 6 is not in use. */
    static final List<String> GENES = Collections.unmodifiableList(Arrays.asList("SPECIES","SPEED","LIFESPAN","FERTILITY","TEMPERATURE_TOLERANCE","NOCTURNAL","HUMIDITY",
            "HUMIDITY_TOLERANCE","TOLERANT_FLYER","CAVE_DWELLING","FLOWER_PROVIDER","FLOWERING","TERRITORY","EFFECT"));
    /** Effects that do nothing bad. Any other needs the whole suit, also those that no one looked at. */
    private static final Set<String> MILD = new HashSet<>(Arrays.asList("forestry.effectNone","forestry.effectBeatific","forestry.effectFertile","forestry.effectExploration",
            "forestry.effectFestiveEaster","forestry.effectSnowing","magicbees.effectCleansing","magicbees.effectDigSpeed","magicbees.effectMoveSpeed","gregtech.effectMachineBoost",
            "extrabees.effect.birthday","extrabees.effect.fireworks"));
    /** Hives of the three mods. A block that only wants a scoop could also be a butterfly cocoon. */
    private static final Set<String> HIVES = new HashSet<>(Arrays.asList("Forestry:beehives","ExtraBees:hive","MagicBees:hive"));

    public enum Role { PRINCESS, DRONE, QUEEN, FRAME, OTHER }
    /** The kinds of housing the bot serves. */
    public enum House { BEE_HOUSE, APIARY, INDUSTRIAL }

    /** One bee: for each gene the two alleles, first the primary one. */
    public static final class Bee {
        public final Role role;
        public final boolean analyzed;
        private final Map<String,String[]> genes = new LinkedHashMap<>();
        public Bee(Role role,boolean analyzed) { this.role = role; this.analyzed = analyzed; }
        /** Unknown numbers are left out, so a new Forestry does not break the reading. */
        public Bee gene(int slot,String one,String two) {
            if (slot>=0 && slot<GENES.size() && slot!=6 && one!=null && two!=null) genes.put(GENES.get(slot),new String[]{one,two});
            return this;
        }
        public String species() { return genes.containsKey("SPECIES") ? genes.get("SPECIES")[0] : ""; }
        public boolean pure() { return genes.containsKey("SPECIES") && genes.get("SPECIES")[0].equals(genes.get("SPECIES")[1]); }
        /** The same as a person sees: the genes only after the analysis. */
        public Map<String,Object> row() {
            Map<String,Object> all = new LinkedHashMap<>();
            all.put("role",role.name().toLowerCase(java.util.Locale.ROOT));
            all.put("species",species());
            all.put("analyzed",analyzed);
            if (analyzed) {
                all.put("pure",pure());
                all.put("genes",new LinkedHashMap<String,Object>(genes));
            }
            return all;
        }
        String[] effect() { return genes.containsKey("EFFECT") ? genes.get("EFFECT") : new String[]{"unknown","unknown"}; }
    }

    /** Null when all is fine, else the reason. Pieces are the parts of the suit the player wears. */
    public static String danger(Bee bee,int pieces) {
        if (pieces>=4) return null;
        for (String e : bee.effect()) if (!MILD.contains(e)) return "This bee can hurt ("+(bee.analyzed ? e : "not analyzed")+"). Wear the whole apiarist suit";
        return null;
    }

    /** The slot for one bee or frame, -1 when all fitting ones are taken. */
    public static int slot(House house,Role role,boolean[] taken) {
        int[] fit;
        switch (role) {
            case PRINCESS: case QUEEN: fit = new int[]{house==House.INDUSTRIAL ? 5 : 0}; break;
            case DRONE: fit = new int[]{house==House.INDUSTRIAL ? 6 : 1}; break;
            case FRAME: fit = house==House.APIARY ? new int[]{9,10,11} : new int[0]; break;
            default: fit = new int[0];
        }
        for (int i : fit) if (i<taken.length && !taken[i]) return i;
        return -1;
    }
    /** Where results lie in a housing without a GregTech machine around it. */
    public static boolean result(House house,int slot) { return house!=House.INDUSTRIAL && slot>=2 && slot<=8; }

    /**
     * Never lose the last princess of a species. Others are the princesses and queens in the bag and in chests and housings nearby.
     * Returns null when the pair may breed.
     */
    public static String risk(Bee princess,Bee drone,Collection<Bee> others) {
        if (drone==null || princess.role!=Role.PRINCESS || !princess.pure()) return null;
        if (drone.pure() && drone.species().equals(princess.species())) return null;
        for (Bee b : others) if ((b.role==Role.PRINCESS || b.role==Role.QUEEN) && b.pure() && b.species().equals(princess.species())) return null;
        return "This is the last pure princess of "+princess.species()+" nearby. Side down allows it";
    }

    /** The cheapest scanner in the bag. A field kit takes paper, a beealyzer honey. Null when neither can work. */
    public static String scanner(boolean kit,int charge,int paper,boolean beealyzer,int honey) {
        if (kit && (charge>0 || paper>0)) return "kit";
        return beealyzer && honey>0 ? "beealyzer" : null;
    }
    /** Sheets that go into the kit. It holds 64 and gets as many as fit, but only once it is empty. */
    public static int refill(int charge,int paper) { return charge>0 ? 0 : Math.min(64,paper); }

    public static boolean hive(String block) {
        int first = block.indexOf(':'), last = block.lastIndexOf(':');
        return HIVES.contains(first==last ? block : block.substring(0,last));
    }
    /** What stops a housing, sorted, so that the script can compare two readings. */
    public static List<String> errors(Collection<String> names) {
        List<String> all = new ArrayList<>(new HashSet<>(names));
        Collections.sort(all);
        return all;
    }
    private Bees() {}
}
