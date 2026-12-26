package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;

/** Which tools to use on a maintenance hatch. */
public final class Upkeep {
    public static final List<String> TOOLS = Arrays.asList("wrench","screwdriver","soft mallet","hard hammer","soldering iron","crowbar");
    public final List<String> use = new ArrayList<>(), missing = new ArrayList<>();
    /** Duct tape repairs everything at once. It is used up, so only when a tool is missing. */
    public final boolean tape;

    public Upkeep(Collection<String> broken,Collection<String> held,boolean tapes) {
        List<String> lack = new ArrayList<>();
        for (String tool : TOOLS) if (broken.contains(tool)) (held.contains(tool) ? use : lack).add(tool);
        tape = tapes && !lack.isEmpty();
        if (tape) use.clear();
        else missing.addAll(lack);
    }
    public int left() { return missing.size(); }
}
